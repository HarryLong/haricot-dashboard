"""Infusion set changes and the settings endpoint."""

from datetime import UTC, datetime, timedelta

import pytest

from app.infusion_api import status
from app.models import InfusionSetChange

NOW = datetime.now(UTC).replace(microsecond=0)


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


def add(session, *days_ago: float):
    for d in days_ago:
        session.add(InfusionSetChange(ts=NOW - timedelta(days=d)))
    session.commit()


def test_record_now(client):
    r = client.post("/api/infusion-sets", json={})
    assert r.status_code == 201
    body = r.json()
    assert body["created"] is True
    assert abs(body["change"]["ts"] / 1000 - NOW.timestamp()) < 60
    assert body["status"]["due_in_s"] == pytest.approx(3 * 86_400, abs=120)


def test_double_press_is_not_recorded_twice(client):
    first = client.post("/api/infusion-sets", json={}).json()
    r = client.post("/api/infusion-sets", json={})
    assert r.status_code == 200
    assert r.json()["created"] is False
    assert r.json()["change"]["id"] == first["change"]["id"]


def test_backdated_entry_with_note(client):
    ts = NOW - timedelta(days=1, hours=2)
    r = client.post("/api/infusion-sets", json={"ts": iso(ts), "note": "  forgot to press  "})
    assert r.status_code == 201
    assert r.json()["change"]["ts"] == int(ts.timestamp() * 1000)
    assert r.json()["change"]["note"] == "forgot to press"


def test_future_entry_is_refused(client):
    r = client.post("/api/infusion-sets", json={"ts": iso(NOW + timedelta(hours=1))})
    assert r.status_code == 422


def test_form_posts_are_refused(client):
    # JSON only: a cross-site HTML form can't record changes.
    r = client.post("/api/infusion-sets", data={"ts": iso(NOW)})
    assert r.status_code == 422


def test_delete_undoes_a_press(client, session):
    created = client.post("/api/infusion-sets", json={}).json()["change"]
    assert client.delete(f"/api/infusion-sets/{created['id']}").status_code == 204
    assert client.delete(f"/api/infusion-sets/{created['id']}").status_code == 404
    assert client.get("/api/infusion-sets/status").json()["last_change"] is None


def test_status_due_and_overdue(session):
    assert status(session, NOW)["last_change"] is None
    add(session, 2)
    s = status(session, NOW)
    assert s["due_in_s"] == pytest.approx(86_400, abs=2)  # 3-day default, changed 2 days ago
    add(session, 0.1)
    assert status(session, NOW)["last_change"]["ts"] == int(
        (NOW - timedelta(days=0.1)).timestamp() * 1000
    )


def test_status_overdue_is_negative(session):
    add(session, 4)
    assert status(session, NOW)["due_in_s"] == pytest.approx(-86_400, abs=2)


def test_statistics(client, session):
    # Changes 10, 7, 4.5, 0.5 days ago -> intervals 3, 2.5, 4 (one late with a 3-day interval).
    add(session, 10, 7, 4.5, 0.5)
    r = client.get(f"/api/infusion-sets?from={iso(NOW - timedelta(days=8))}&to={iso(NOW)}")
    body = r.json()
    assert [round(c["interval_days"], 2) for c in body["changes"]] == [3.0, 2.5, 4.0]
    stats = body["stats"]
    assert stats["count"] == 3
    assert stats["mean_days"] == pytest.approx(9.5 / 3)
    assert stats["min_days"] == pytest.approx(2.5) and stats["max_days"] == pytest.approx(4)
    assert stats["late"] == 1


def test_first_change_without_previous_has_no_interval(client, session):
    add(session, 1)
    body = client.get(
        f"/api/infusion-sets?from={iso(NOW - timedelta(days=2))}&to={iso(NOW)}"
    ).json()
    assert body["changes"][0]["interval_days"] is None
    assert body["stats"]["mean_days"] is None


def test_list_all_without_window(client, session):
    add(session, 400, 10, 1)  # older than any window limit
    body = client.get("/api/infusion-sets").json()
    assert len(body["changes"]) == 3
    assert body["changes"][0]["interval_days"] is None
    assert client.get(f"/api/infusion-sets?from={iso(NOW)}").status_code == 422


def test_edit_time_and_note(client, session):
    created = client.post("/api/infusion-sets", json={"note": "abdomen"}).json()["change"]
    new_ts = NOW - timedelta(hours=5)
    r = client.patch(f"/api/infusion-sets/{created['id']}", json={"ts": iso(new_ts)})
    assert r.status_code == 200
    assert r.json()["ts"] == int(new_ts.timestamp() * 1000)
    assert r.json()["note"] == "abdomen"  # untouched
    r = client.patch(f"/api/infusion-sets/{created['id']}", json={"note": ""})
    assert r.json()["note"] is None


def test_edit_refuses_clash_future_and_missing(client, session):
    add(session, 2)
    created = client.post("/api/infusion-sets", json={}).json()["change"]
    near_other = NOW - timedelta(days=2) + timedelta(minutes=10)
    url = f"/api/infusion-sets/{created['id']}"
    assert client.patch(url, json={"ts": iso(near_other)}).status_code == 409
    assert client.patch(url, json={"ts": iso(NOW + timedelta(hours=2))}).status_code == 422
    assert client.patch("/api/infusion-sets/999999", json={"note": "x"}).status_code == 404
    # moving an entry a few minutes (within its own 30-min window) is fine
    assert client.patch(url, json={"ts": iso(NOW - timedelta(minutes=10))}).status_code == 200


def test_settings_default_and_update(client, session):
    assert client.get("/api/settings").json() == {"infusion_set_interval_days": 3.0}
    r = client.put("/api/settings", json={"infusion_set_interval_days": 2.5})
    assert r.status_code == 200 and r.json()["infusion_set_interval_days"] == 2.5
    add(session, 2)
    assert status(session, NOW)["due_in_s"] == pytest.approx(0.5 * 86_400, abs=2)


@pytest.mark.parametrize("bad", [0.5, 15, 2.3, "x"])
def test_settings_validation(client, bad):
    assert client.put("/api/settings", json={"infusion_set_interval_days": bad}).status_code == 422
