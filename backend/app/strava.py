"""Strava API client: OAuth tokens (encrypted at rest), rate limits, storing activities.

Data obtained through the Strava API is shown only to the athlete and never fed to AI models
(Strava API terms): nothing here may be exposed through the MCP server.

Rate limits: Strava allows 100 read requests per 15 min and 1,000 per day (overall 200/2,000).
Usage comes back in the X-ReadRateLimit-* headers (X-RateLimit-* as fallback) and is kept in
the `setting` table. The 15-min windows start at :00/:15/:30/:45, the day at 00:00 UTC.
Background work (backfill) stops at 80 % of a window, leaving the rest for fresh activities.
"""

import base64
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import SessionLocal
from app.jobs import HIGH, Postpone
from app.models import Activity, ActivityStream, Setting

API = "https://www.strava.com/api/v3"
OAUTH = "https://www.strava.com/oauth"
SCOPE = "read,activity:read_all"
STREAM_KEYS = (
    "time,distance,latlng,altitude,velocity_smooth,heartrate,cadence,watts,temp,grade_smooth"
)
# Strava stream type -> activity_stream column
STREAM_COLUMNS = {
    "time": "time_s",
    "distance": "distance_m",
    "altitude": "altitude_m",
    "velocity_smooth": "velocity_ms",
    "heartrate": "heartrate",
    "cadence": "cadence",
    "watts": "watts",
    "grade_smooth": "grade_pct",
    "temp": "temp_c",
    "latlng": "latlng",
}
# Left out of `raw`: segment efforts can be ~100 kB per ride and are not used.
RAW_DROP = {"segment_efforts"}
DETAILED = 3  # Strava resource_state of a full activity (2 = summary from a list)

AUTH_KEY = "strava.auth"
RATE_KEY = "strava.rate"
WEBHOOK_KEY = "strava.webhook"
BACKGROUND_SHARE = 0.8

# Tests swap in an httpx.MockTransport; nothing here ever reaches Strava from a test.
transport: httpx.BaseTransport | None = None


class StravaError(Exception):
    pass


class NotConnected(StravaError):
    pass


class NotFound(StravaError):
    pass


def http() -> httpx.Client:
    return httpx.Client(timeout=30, transport=transport)


def is_configured() -> bool:
    s = get_settings()
    return bool(s.strava_client_id and s.strava_client_secret and s.app_encryption_key)


# --- secrets ------------------------------------------------------------------------------


def _key_bytes() -> bytes:
    key = get_settings().app_encryption_key
    if not key:
        raise StravaError("APP_ENCRYPTION_KEY is not set")
    return hashlib.sha256(key.encode()).digest()


def _fernet() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(_key_bytes()))


def sign_state(now: float | None = None) -> str:
    """OAuth `state`: a timestamp signed with our key, so the callback only accepts a flow
    started here (no server-side session needed)."""
    ts = str(int(now if now is not None else time.time()))
    mac = hmac.new(_key_bytes(), f"strava-oauth:{ts}".encode(), hashlib.sha256).hexdigest()
    return f"{ts}.{mac}"


def check_state(state: str, max_age_s: int = 900) -> bool:
    ts, _, _mac = state.partition(".")
    if not ts.isdigit() or time.time() - int(ts) > max_age_s:
        return False
    return hmac.compare_digest(state, sign_state(int(ts)))


# --- settings rows ------------------------------------------------------------------------


def get_setting(session: Session, key: str, *, lock: bool = False) -> Any:
    query = select(Setting.value).where(Setting.key == key)
    return session.scalar(query.with_for_update() if lock else query)


def put_setting(session: Session, key: str, value: Any) -> None:
    stmt = insert(Setting).values(key=key, value=value)
    session.execute(stmt.on_conflict_do_update(index_elements=[Setting.key], set_={"value": value}))


def drop_setting(session: Session, key: str) -> None:
    session.execute(delete(Setting).where(Setting.key == key))


# --- OAuth --------------------------------------------------------------------------------


def redirect_uri() -> str:
    return f"{get_settings().fitness_base_url.rstrip('/')}/strava/callback"


def authorize_url(state: str) -> str:
    params = {
        "client_id": get_settings().strava_client_id,
        "redirect_uri": redirect_uri(),
        "response_type": "code",
        "approval_prompt": "auto",
        "scope": SCOPE,
        "state": state,
    }
    return str(httpx.URL(f"{OAUTH}/authorize", params=params))


def _token_request(data: dict[str, str]) -> dict[str, Any]:
    s = get_settings()
    form = {"client_id": s.strava_client_id, "client_secret": s.strava_client_secret, **data}
    with http() as client:
        r = client.post(f"{OAUTH}/token", data=form)
    if r.status_code >= 400:
        raise StravaError(f"Strava token request failed ({r.status_code})")
    return r.json()


def _save_tokens(session: Session, auth: dict[str, Any], tokens: dict[str, Any]) -> None:
    secret = {k: tokens[k] for k in ("access_token", "refresh_token", "expires_at")}
    auth = {**auth, "token": _fernet().encrypt(json.dumps(secret).encode()).decode()}
    put_setting(session, AUTH_KEY, auth)


def connect(session: Session, code: str, scope: str) -> dict[str, Any]:
    """Exchange the OAuth code and store the tokens. Commits. Returns the public auth info."""
    tokens = _token_request({"code": code, "grant_type": "authorization_code"})
    athlete = tokens.get("athlete") or {}
    name = " ".join(p for p in (athlete.get("firstname"), athlete.get("lastname")) if p)
    auth = {
        "athlete_id": athlete.get("id"),
        "athlete_name": name or None,
        "scope": scope,
        "connected_at": datetime.now(UTC).isoformat(),
    }
    _save_tokens(session, auth, tokens)
    session.commit()
    return auth


def auth_info(session: Session) -> dict[str, Any] | None:
    """Connection details without the tokens, or None when not connected."""
    auth = get_setting(session, AUTH_KEY)
    return {k: v for k, v in auth.items() if k != "token"} if auth else None


def access_token() -> str:
    """A valid access token, refreshed (and stored) when it expires within 5 min.

    Uses its own session, so the caller's pending changes are neither committed nor lost.
    The row lock serialises refreshes between the app and the worker."""
    with SessionLocal() as own:
        auth = get_setting(own, AUTH_KEY, lock=True)
        if not auth:
            raise NotConnected("Strava is not connected")
        try:
            secret = json.loads(_fernet().decrypt(auth["token"].encode()))
        except InvalidToken as exc:
            raise NotConnected(
                "stored Strava tokens unreadable (APP_ENCRYPTION_KEY changed?)"
            ) from exc
        if secret["expires_at"] - 300 > time.time():
            return secret["access_token"]
        tokens = _token_request(
            {"grant_type": "refresh_token", "refresh_token": secret["refresh_token"]}
        )
        _save_tokens(own, auth, tokens)
        own.commit()
        return tokens["access_token"]


def disconnect(session: Session) -> None:
    """Revoke our access at Strava (best effort) and forget the tokens. Commits.
    Stored activities stay."""
    try:
        token = access_token()
        with http() as client:
            client.post(f"{OAUTH}/deauthorize", data={"access_token": token})
    except StravaError:
        pass
    drop_setting(session, AUTH_KEY)
    session.commit()


# --- rate limits --------------------------------------------------------------------------


def _window_start(now: datetime) -> datetime:
    return now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)


def _day_start(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _usage(now: datetime) -> tuple[list[int], list[int]] | None:
    """(usage, limit) as [15-min, day], with windows that have rolled over reset to 0."""
    with SessionLocal() as own:
        rate = get_setting(own, RATE_KEY)
    if not rate:
        return None
    at = datetime.fromisoformat(rate["at"])
    usage = list(rate["usage"])
    if at < _window_start(now):
        usage[0] = 0
    if at < _day_start(now):
        usage[1] = 0
    return usage, list(rate["limit"])


def budget_wait(priority: int, now: datetime | None = None) -> datetime | None:
    """When a request of this priority may go out, or None if it may go now."""
    now = now or datetime.now(UTC)
    state = _usage(now)
    if state is None:
        return None
    usage, limit = state
    share = 1.0 if priority >= HIGH else BACKGROUND_SHARE
    if usage[1] >= limit[1] * share:
        return _day_start(now) + timedelta(days=1, minutes=1)
    if usage[0] >= limit[0] * share:
        return _window_start(now) + timedelta(minutes=15, seconds=30)
    return None


def _record_usage(response: httpx.Response) -> None:
    for prefix in ("x-readratelimit", "x-ratelimit"):
        usage = response.headers.get(f"{prefix}-usage")
        limit = response.headers.get(f"{prefix}-limit")
        if usage and limit:
            try:
                value = {
                    "at": datetime.now(UTC).isoformat(),
                    "usage": [int(x) for x in usage.split(",")[:2]],
                    "limit": [int(x) for x in limit.split(",")[:2]],
                }
            except ValueError:
                return
            with SessionLocal() as own:
                put_setting(own, RATE_KEY, value)
                own.commit()
            return


def api_get(path: str, params: dict[str, Any] | None = None, *, priority: int) -> Any:
    """GET a Strava API resource. Raises Postpone (rate limit), NotFound, NotConnected."""
    until = budget_wait(priority)
    if until:
        raise Postpone(until, "Strava rate limit: waiting for the next window")
    token = access_token()
    with http() as client:
        r = client.get(f"{API}{path}", params=params, headers={"Authorization": f"Bearer {token}"})
    _record_usage(r)
    if r.status_code == 429:
        now = datetime.now(UTC)
        until = budget_wait(HIGH, now) or _window_start(now) + timedelta(minutes=15, seconds=30)
        raise Postpone(until, "Strava answered 429 Too Many Requests")
    if r.status_code == 401:
        raise NotConnected("Strava rejected the token (access revoked?)")
    if r.status_code == 404:
        raise NotFound(path)
    if r.status_code >= 400:
        raise StravaError(f"Strava GET {path} failed ({r.status_code})")
    return r.json()


# --- activities ---------------------------------------------------------------------------


def _ts(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def activity_values(data: dict[str, Any]) -> dict[str, Any]:
    """Columns of `activity` from a Strava activity (summary or detailed)."""
    return {
        "strava_id": data["id"],
        "name": data.get("name") or "",
        "sport_type": data.get("sport_type") or data.get("type") or "Workout",
        "start_ts": _ts(data["start_date"]),
        "elapsed_s": int(data.get("elapsed_time") or 0),
        "moving_s": int(data.get("moving_time") or 0),
        "distance_m": float(data.get("distance") or 0),
        "elevation_gain_m": data.get("total_elevation_gain"),
        "avg_hr": data.get("average_heartrate"),
        "avg_watts": data.get("average_watts"),
        "trainer": bool(data.get("trainer")),
        "raw": {k: v for k, v in data.items() if k not in RAW_DROP},
    }


def stream_values(activity_id: int, streams: dict[str, Any]) -> dict[str, Any] | None:
    """Columns of `activity_stream` from Strava streams (key_by_type=true); None if no time."""
    if "time" not in streams:
        return None
    values: dict[str, Any] = {"activity_id": activity_id}
    for stream_type, column in STREAM_COLUMNS.items():
        data = (streams.get(stream_type) or {}).get("data")
        values[column] = data if data else None
    values["time_s"] = [int(t) for t in values["time_s"]]
    return values


def store_activity(
    session: Session, detail: dict[str, Any], streams: dict[str, Any] | None
) -> None:
    """Upsert a detailed activity and its streams. Does not commit."""
    values = activity_values(detail)
    stmt = insert(Activity).values(**values)
    update = {k: v for k, v in values.items() if k != "strava_id"}
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[Activity.strava_id], set_={**update, "fetched_at": datetime.now(UTC)}
        )
    )
    stream = stream_values(detail["id"], streams or {})
    if stream is None:
        session.execute(delete(ActivityStream).where(ActivityStream.activity_id == detail["id"]))
        return
    stmt = insert(ActivityStream).values(**stream)
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[ActivityStream.activity_id],
            set_={k: v for k, v in stream.items() if k != "activity_id"},
        )
    )


def store_summary(session: Session, summary: dict[str, Any]) -> bool:
    """Insert an activity from a list (summary) unless we have it. Returns True if new.
    Never overwrites: a stored activity may already be the detailed version."""
    stmt = insert(Activity).values(**activity_values(summary)).on_conflict_do_nothing()
    return session.execute(stmt.returning(Activity.strava_id)).scalar() is not None


def delete_activity(session: Session, strava_id: int) -> None:
    session.execute(delete(Activity).where(Activity.strava_id == strava_id))


# --- webhook subscription -----------------------------------------------------------------


def webhook_callback_url() -> str:
    return f"{get_settings().fitness_base_url.rstrip('/')}/strava/webhook"


def webhook_possible() -> bool:
    """Strava can only reach a public https address (the Pi), not the development PC."""
    return webhook_callback_url().startswith("https://")


def _app_credentials() -> dict[str, str]:
    s = get_settings()
    return {"client_id": s.strava_client_id, "client_secret": s.strava_client_secret}


def ensure_webhook(session: Session) -> dict[str, Any]:
    """Make sure Strava pushes events to our webhook; create the subscription if needed.

    Strava allows one subscription per API app. Creating it makes Strava call our GET
    /strava/webhook while this request is still open (served by another worker thread).
    Commits and returns the stored subscription."""
    callback = webhook_callback_url()
    with http() as client:
        r = client.get(f"{API}/push_subscriptions", params=_app_credentials())
        if r.status_code >= 400:
            raise StravaError(f"could not list webhook subscriptions ({r.status_code})")
        existing = next((s for s in r.json() if s.get("callback_url") == callback), None)
        if existing is None:
            for other in r.json():  # one per app: an old address has to go first
                client.delete(f"{API}/push_subscriptions/{other['id']}", params=_app_credentials())
            r = client.post(
                f"{API}/push_subscriptions",
                data={
                    **_app_credentials(),
                    "callback_url": callback,
                    "verify_token": get_settings().strava_verify_token,
                },
            )
            if r.status_code >= 400:
                raise StravaError(
                    f"Strava refused the webhook subscription ({r.status_code}): {r.text[:300]}"
                )
            existing = r.json()
    value = {"id": existing["id"], "callback_url": callback, "since": datetime.now(UTC).isoformat()}
    put_setting(session, WEBHOOK_KEY, value)
    session.commit()
    return value
