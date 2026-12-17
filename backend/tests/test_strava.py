"""Strava sync: OAuth, webhook, fetch, backfill, rate limits, nightly check.

Everything runs against FakeStrava (an httpx.MockTransport) with made-up activities: no test
ever talks to Strava, and no real Strava data is used.
"""

import json
import re
import time
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app import jobs, strava, strava_api, strava_sync
from app.models import Activity, ActivityStream, Job, Setting

ATHLETE = 42
JSON = {"Content-Type": "application/json"}


def ride(i: int, start: datetime, detailed: bool = True) -> dict:
    data = {
        "id": i,
        "resource_state": 3 if detailed else 2,
        "name": f"Test ride {i}",
        "sport_type": "Ride",
        "type": "Ride",
        "start_date": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "elapsed_time": 3700,
        "moving_time": 3600,
        "distance": 30000.0 + i,
        "total_elevation_gain": 320.0,
        "average_heartrate": 141.5,
        "average_watts": 201.0,
        "trainer": False,
        "athlete": {"id": ATHLETE},
    }
    if detailed:
        data["segment_efforts"] = [{"id": 1, "name": "big and unused"}]
    return data


class FakeStrava:
    def __init__(self) -> None:
        self.activities: dict[int, dict] = {}
        self.streams: dict[int, dict] = {}
        self.subscriptions: list[dict] = []
        self.usage = [1, 10]
        self.limit = [100, 1000]
        self.requests: list[httpx.Request] = []
        self.token_counter = 0

    def add(self, i: int, start: datetime, with_streams: bool = True) -> None:
        self.activities[i] = ride(i, start)
        if with_streams:
            self.streams[i] = {
                "time": {"data": [0, 1, 2, 4]},
                "watts": {"data": [180, None, 220, 240]},
                "heartrate": {"data": [120, 121, 125, 130]},
                "latlng": {"data": [[46.5, 6.6], [46.5, 6.61], [46.5, 6.62], [46.5, 6.63]]},
                "velocity_smooth": {"data": [8.1, 8.2, 8.0, 8.4]},
            }

    def _tokens(self) -> dict:
        self.token_counter += 1
        return {
            "access_token": f"access-{self.token_counter}",
            "refresh_token": f"refresh-{self.token_counter}",
            "expires_at": int(time.time()) + 6 * 3600,
            "athlete": {"id": ATHLETE, "firstname": "Test", "lastname": "Rider"},
        }

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path, method = request.url.path, request.method
        if path == "/oauth/token":
            return httpx.Response(200, json=self._tokens())
        if path == "/oauth/deauthorize":
            return httpx.Response(200, json={})
        if path.startswith("/api/v3/push_subscriptions"):
            if method == "GET":
                return httpx.Response(200, json=self.subscriptions)
            if method == "POST":
                form = parse_qs(request.content.decode())
                sub = {"id": 777, "callback_url": form["callback_url"][0]}
                self.subscriptions = [sub]
                return httpx.Response(201, json=sub)
            self.subscriptions = []
            return httpx.Response(204)

        assert request.headers["authorization"].startswith("Bearer access-")
        self.usage = [self.usage[0] + 1, self.usage[1] + 1]
        headers = {
            "X-ReadRateLimit-Usage": f"{self.usage[0]},{self.usage[1]}",
            "X-ReadRateLimit-Limit": f"{self.limit[0]},{self.limit[1]}",
        }
        if m := re.fullmatch(r"/api/v3/activities/(\d+)/streams", path):
            streams = self.streams.get(int(m[1]))
            return httpx.Response(200 if streams else 404, json=streams or {}, headers=headers)
        if m := re.fullmatch(r"/api/v3/activities/(\d+)", path):
            activity = self.activities.get(int(m[1]))
            return httpx.Response(200 if activity else 404, json=activity or {}, headers=headers)
        if path == "/api/v3/athlete/activities":
            q = request.url.params
            after = int(q.get("after", 0))
            listed = sorted(
                (
                    a
                    for a in self.activities.values()
                    if strava._ts(a["start_date"]).timestamp() > after
                ),
                key=lambda a: a["start_date"],
                reverse=True,
            )
            page, per_page = int(q["page"]), int(q["per_page"])
            chunk = listed[(page - 1) * per_page : page * per_page]
            summaries = [{**a, "resource_state": 2} for a in chunk]
            for s in summaries:
                s.pop("segment_efforts", None)
            return httpx.Response(200, json=summaries, headers=headers)
        return httpx.Response(404, json={})


@pytest.fixture
def fake(monkeypatch):
    fake = FakeStrava()
    monkeypatch.setattr(strava, "transport", httpx.MockTransport(fake))
    return fake


def connect(client) -> None:
    r = client.get("/strava/connect", follow_redirects=False)
    assert r.status_code == 302
    state = parse_qs(urlparse(r.headers["location"]).query)["state"][0]
    r = client.get(
        "/strava/callback",
        params={"state": state, "code": "abc", "scope": "read,activity:read_all"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert r.headers["location"] == "https://fitness.example.test/?strava=connected"


def run_queue(session) -> int:
    return strava_sync.process(session, budget_s=30)


def test_connect_stores_encrypted_tokens_subscribes_and_starts_backfill(client, session, fake):
    r = client.get("/strava/connect", follow_redirects=False)
    url = urlparse(r.headers["location"])
    q = parse_qs(url.query)
    assert url.netloc == "www.strava.com" and q["client_id"] == ["4242"]
    assert q["scope"] == ["read,activity:read_all"]
    assert q["redirect_uri"] == ["https://fitness.example.test/strava/callback"]

    connect(client)
    stored = session.scalar(select(Setting.value).where(Setting.key == strava.AUTH_KEY))
    assert stored["athlete_id"] == ATHLETE and stored["athlete_name"] == "Test Rider"
    assert "access-1" not in json.dumps(stored) and "refresh-1" not in json.dumps(stored)
    assert strava.access_token() == "access-1"

    assert fake.subscriptions == [
        {"id": 777, "callback_url": "https://fitness.example.test/strava/webhook"}
    ]
    status = client.get("/api/strava/status").json()
    assert status["connected"] and status["athlete_name"] == "Test Rider"
    assert status["webhook"] == {
        "possible": True,
        "active": True,
        "since": status["webhook"]["since"],
    }
    assert status["backfill"]["finished_at"] is None
    assert status["queue"] == {"waiting": 1, "failed": 0}


def test_callback_rejects_forged_state_and_missing_scope(client, fake):
    r = client.get(
        "/strava/callback", params={"state": "123.abc", "code": "x"}, follow_redirects=False
    )
    assert r.status_code == 400
    old = strava.sign_state(time.time() - 3600)
    r = client.get("/strava/callback", params={"state": old, "code": "x"}, follow_redirects=False)
    assert r.status_code == 400

    state = strava.sign_state()
    r = client.get(
        "/strava/callback",
        params={"state": state, "code": "x", "scope": "read"},
        follow_redirects=False,
    )
    assert r.headers["location"].endswith("?strava=scope")
    r = client.get(
        "/strava/callback",
        params={"state": state, "error": "access_denied"},
        follow_redirects=False,
    )
    assert r.headers["location"].endswith("?strava=denied")
    assert client.get("/api/strava/status").json()["connected"] is False


def test_local_callback_lands_on_fitness_localhost(monkeypatch):
    monkeypatch.setattr(strava_api.get_settings(), "fitness_base_url", "http://localhost:8000")
    assert strava.redirect_uri() == "http://localhost:8000/strava/callback"
    assert strava_api.fitness_ui_url(strava="connected") == (
        "http://fitness.localhost:8000/?strava=connected"
    )
    assert not strava.webhook_possible()


def test_webhook_verification(client):
    params = {
        "hub.mode": "subscribe",
        "hub.challenge": "c-123",
        "hub.verify_token": "test-verify-token",
    }
    r = client.get("/strava/webhook", params=params)
    assert r.status_code == 200 and r.json() == {"hub.challenge": "c-123"}
    r = client.get("/strava/webhook", params={**params, "hub.verify_token": "wrong"})
    assert r.status_code == 403


def event(object_id: int, aspect: str = "create", owner: int = ATHLETE, sub: int = 777, **extra):
    return {
        "object_type": "activity",
        "object_id": object_id,
        "aspect_type": aspect,
        "owner_id": owner,
        "subscription_id": sub,
        "updates": {},
        "event_time": 1,
        **extra,
    }


def test_webhook_event_fetches_activity_and_streams(client, session, fake):
    connect(client)
    session.execute(Job.__table__.delete())  # skip the initial backfill here
    session.commit()
    start = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)
    fake.add(1001, start)

    assert client.post("/strava/webhook", json=event(1001)).status_code == 200
    job = session.scalar(select(Job).where(Job.kind == strava_sync.FETCH))
    assert job.payload == {"id": 1001} and job.priority == jobs.HIGH
    assert run_queue(session) == 1

    activity = session.get(Activity, 1001)
    assert activity.name == "Test ride 1001" and activity.start_ts == start
    assert activity.moving_s == 3600 and activity.avg_watts == 201.0
    assert "segment_efforts" not in activity.raw and activity.raw["resource_state"] == 3
    stream = session.get(ActivityStream, 1001)
    assert stream.time_s == [0, 1, 2, 4] and stream.watts == [180, None, 220, 240]
    assert stream.latlng[1] == [46.5, 6.61] and stream.altitude_m is None

    # Edited on Strava: fetched again and updated in place.
    fake.activities[1001]["name"] = "Renamed"
    client.post("/strava/webhook", json=event(1001, "update", updates={"title": "Renamed"}))
    run_queue(session)
    session.expire_all()
    assert session.get(Activity, 1001).name == "Renamed"

    client.post("/strava/webhook", json=event(1001, "delete"))
    session.expire_all()
    assert session.get(Activity, 1001) is None and session.get(ActivityStream, 1001) is None


def test_webhook_ignores_other_athletes_and_subscriptions(client, session, fake):
    connect(client)
    session.execute(Job.__table__.delete())
    session.commit()
    client.post("/strava/webhook", json=event(5, owner=999))
    client.post("/strava/webhook", json=event(6, sub=1))
    assert session.scalar(select(Job)) is None


def test_athlete_deauthorization_forgets_tokens(client, session, fake):
    connect(client)
    body = {**event(ATHLETE), "object_type": "athlete", "aspect_type": "update"}
    body["updates"] = {"authorized": "false"}
    client.post("/strava/webhook", json=body)
    assert client.get("/api/strava/status").json()["connected"] is False


def test_manual_activity_without_streams(client, session, fake):
    connect(client)
    fake.add(7, datetime(2026, 12, 1, tzinfo=UTC), with_streams=False)
    jobs.enqueue(session, strava_sync.FETCH, {"id": 7}, priority=jobs.HIGH)
    session.commit()
    run_queue(session)
    assert session.get(Activity, 7) is not None and session.get(ActivityStream, 7) is None


def test_backfill_pages_stores_summaries_then_details(client, session, fake):
    fake.limit = [10_000, 100_000]  # rate limits are tested separately
    base = datetime(2025, 1, 1, tzinfo=UTC)
    for i in range(1, 206):  # two pages of 200
        fake.add(i, base + timedelta(days=i), with_streams=i % 2 == 0)
    connect(client)  # first connection queues the backfill
    while run_queue(session):
        pass

    assert session.query(Activity).count() == 205
    assert session.query(ActivityStream).count() == 102
    detailed = session.scalars(select(Activity.raw["resource_state"].as_integer())).all()
    assert set(detailed) == {3}
    status = client.get("/api/strava/status").json()
    assert status["backfill"]["counts"] == {"listed": 205, "new": 205, "queued": 205, "pages": 2}
    assert status["backfill"]["finished_at"] is not None
    assert status["activities"]["total"] == 205 and status["activities"]["detailed"] == 205
    assert status["queue"] == {"waiting": 0, "failed": 0}

    # A second backfill finds everything fetched already and queues nothing.
    r = client.post("/api/strava/backfill", json={})
    assert r.status_code == 200
    while run_queue(session):
        pass
    assert client.get("/api/strava/status").json()["backfill"]["counts"]["queued"] == 0


def test_backfill_leaves_room_for_new_activities_under_the_rate_limit(client, session, fake):
    connect(client)
    session.execute(Job.__table__.delete())
    session.commit()
    for i in range(1, 4):
        fake.add(i, datetime(2026, 1, i, tzinfo=UTC))
        jobs.enqueue(session, strava_sync.FETCH, {"id": i})  # backfill priority
    fake.add(99, datetime(2026, 12, 15, tzinfo=UTC))
    session.commit()
    fake.usage = [78, 100]  # 80 % of 100 is reached after the next request

    client.post("/strava/webhook", json=event(99))
    run_queue(session)
    assert session.get(Activity, 99) is not None  # the fresh ride went first
    waiting = session.scalars(select(Job).where(Job.status == "queued")).all()
    assert len(waiting) == 3
    assert all(j.run_after > datetime.now(UTC) for j in waiting if j.error)
    status = client.get("/api/strava/status").json()
    assert status["paused_until"] is not None


def test_token_is_refreshed_when_expired(client, session, fake):
    connect(client)
    auth = session.scalar(select(Setting).where(Setting.key == strava.AUTH_KEY))
    secret = json.loads(strava._fernet().decrypt(auth.value["token"].encode()))
    secret["expires_at"] = int(time.time()) + 60
    auth.value = {
        **auth.value,
        "token": strava._fernet().encrypt(json.dumps(secret).encode()).decode(),
    }
    session.commit()

    assert strava.access_token() == "access-2"
    assert strava.access_token() == "access-2"  # stored, not refreshed again
    refreshes = [r for r in fake.requests if r.url.path == "/oauth/token"]
    assert "grant_type=refresh_token" in refreshes[-1].content.decode()
    assert "refresh_token=refresh-1" in refreshes[-1].content.decode()


def test_reconcile_adds_missed_and_drops_deleted(client, session, fake):
    connect(client)
    session.execute(Job.__table__.delete())
    session.commit()
    now = datetime.now(UTC)
    fake.add(1, now - timedelta(days=2))
    fake.add(2, now - timedelta(days=1))
    strava.store_activity(session, ride(3, now - timedelta(days=3)), None)  # gone on Strava
    strava.store_activity(session, ride(4, now - timedelta(days=30)), None)  # older: untouched
    strava.store_activity(session, fake.activities[2], None)  # unchanged
    session.commit()

    jobs.enqueue(session, strava_sync.RECONCILE)
    session.commit()
    while run_queue(session):
        pass
    session.expire_all()
    assert sorted(session.scalars(select(Activity.strava_id))) == [1, 2, 4]
    fetched = [r.url.path for r in fake.requests if r.url.path.startswith("/api/v3/activities/")]
    assert "/api/v3/activities/1" in fetched and "/api/v3/activities/2" not in fetched


def test_actions_need_json_and_disconnect_keeps_activities(client, session, fake):
    connect(client)
    assert client.post("/api/strava/backfill").status_code == 415
    strava.store_activity(session, ride(5, datetime(2026, 5, 5, tzinfo=UTC)), None)
    session.commit()

    assert client.post("/api/strava/disconnect", json={}).status_code == 204
    status = client.get("/api/strava/status").json()
    assert status["connected"] is False and status["activities"]["total"] == 1
    assert status["queue"]["waiting"] == 0
    assert any(r.url.path == "/oauth/deauthorize" for r in fake.requests)
    assert client.post("/api/strava/backfill", json={}).status_code == 409


def test_failing_job_is_retried_then_marked_failed(session):
    job = jobs.enqueue(session, "boom")
    session.commit()

    def explode(_session, _job):
        raise RuntimeError("nope")

    for _ in range(jobs.MAX_ATTEMPTS):
        session.execute(Job.__table__.update().values(run_after=datetime.now(UTC)))
        session.commit()
        claimed = jobs.claim(session, ["boom"])
        jobs.run_one(session, claimed, explode)
    session.refresh(job)
    assert job.status == "failed" and job.error == "RuntimeError: nope"
    assert jobs.claim(session, ["boom"]) is None
