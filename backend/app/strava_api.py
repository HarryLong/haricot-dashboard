"""Strava endpoints: OAuth connect, webhook, and the status card's API.

- /strava/connect, /strava/callback: browser OAuth flow, behind Cloudflare Access.
- /strava/webhook: called by Strava (Access bypass). GET answers the subscription check with
  STRAVA_VERIFY_TOKEN; POST events only queue work (Strava wants 200 within 2 s) and are
  ignored unless they carry our subscription id and athlete id.
- /api/strava/*: status, backfill, webhook setup, disconnect (private API).
"""

import logging
from datetime import datetime
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import jobs, strava, strava_sync
from app.api_common import epoch_ms, private_router
from app.auth import require_access
from app.config import get_settings
from app.db import get_session
from app.models import Activity, ImportRun, Job

log = logging.getLogger(__name__)

SessionDep = Annotated[Session, Depends(get_session)]

webhook_router = APIRouter()
browser_router = APIRouter(prefix="/strava", dependencies=[Depends(require_access)])
router = private_router()


def fitness_ui_url(**query: str) -> str:
    """The fitness side's start page. Locally the Strava callback has to land on
    localhost (the only non-public address Strava accepts), while the fitness side is
    served at fitness.localhost."""
    url = httpx.URL(get_settings().fitness_base_url)
    if url.host in ("localhost", "127.0.0.1"):
        url = url.copy_with(host="fitness.localhost")
    return str(url.copy_with(path="/", params=query or None))


# --- OAuth --------------------------------------------------------------------------------


@browser_router.get("/connect")
def connect() -> RedirectResponse:
    if not strava.is_configured():
        raise HTTPException(
            503, "Strava is not configured (STRAVA_CLIENT_ID/SECRET, APP_ENCRYPTION_KEY)"
        )
    return RedirectResponse(strava.authorize_url(strava.sign_state()), status_code=302)


@browser_router.get("/callback")
def callback(
    session: SessionDep,
    state: Annotated[str, Query(max_length=200)] = "",
    code: Annotated[str | None, Query(max_length=200)] = None,
    scope: Annotated[str, Query(max_length=200)] = "",
    error: Annotated[str | None, Query(max_length=200)] = None,
) -> RedirectResponse:
    if not strava.check_state(state):
        raise HTTPException(
            400, "invalid or expired OAuth state; start again from the fitness page"
        )
    if error or not code:
        return RedirectResponse(fitness_ui_url(strava="denied"), status_code=302)
    if "activity:read_all" not in scope.split(","):
        # Without it private activities are missing, and the nightly check would drop them.
        return RedirectResponse(fitness_ui_url(strava="scope"), status_code=302)
    try:
        strava.connect(session, code, scope)
    except strava.StravaError:
        log.exception("Strava connect failed")
        return RedirectResponse(fitness_ui_url(strava="failed"), status_code=302)
    if strava.webhook_possible():
        try:
            strava.ensure_webhook(session)
        except (strava.StravaError, httpx.HTTPError):
            log.exception("Strava webhook setup failed; retry from the fitness page")
    first_time = not session.scalar(
        select(ImportRun.id).where(ImportRun.kind == strava_sync.BACKFILL)
    )
    if first_time:
        strava_sync.start_backfill(session)
    return RedirectResponse(fitness_ui_url(strava="connected"), status_code=302)


# --- webhook ------------------------------------------------------------------------------


@webhook_router.get("/strava/webhook")
def webhook_check(
    mode: Annotated[str, Query(alias="hub.mode", max_length=50)] = "",
    token: Annotated[str, Query(alias="hub.verify_token", max_length=200)] = "",
    challenge: Annotated[str, Query(alias="hub.challenge", max_length=200)] = "",
) -> dict[str, str]:
    expected = get_settings().strava_verify_token
    if mode != "subscribe" or not expected or token != expected:
        raise HTTPException(403, "verification failed")
    return {"hub.challenge": challenge}


class StravaEvent(BaseModel):
    object_type: str = Field(max_length=20)
    object_id: int
    aspect_type: str = Field(max_length=20)
    owner_id: int
    subscription_id: int
    updates: dict[str, Any] = {}


@webhook_router.post("/strava/webhook")
def webhook_event(event: StravaEvent, session: SessionDep) -> dict[str, bool]:
    auth = strava.auth_info(session)
    subscription = strava.get_setting(session, strava.WEBHOOK_KEY)
    ours = (
        auth is not None
        and event.owner_id == auth.get("athlete_id")
        and (subscription is None or event.subscription_id == subscription.get("id"))
    )
    if not ours:
        log.info("Strava event ignored (not our subscription/athlete)")
        return {"ok": True}  # 200 anyway, or Strava keeps retrying
    if event.object_type == "activity":
        if event.aspect_type == "delete":
            strava.delete_activity(session, event.object_id)
        else:
            strava_sync.queue_fetch(session, event.object_id)
    elif event.object_type == "athlete" and str(event.updates.get("authorized")) == "false":
        strava.drop_setting(session, strava.AUTH_KEY)  # access revoked on strava.com
    session.commit()
    return {"ok": True}


# --- status card --------------------------------------------------------------------------


def require_json(request: Request) -> None:
    """Actions take a JSON body: a cross-site form cannot send one without a CORS preflight."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        raise HTTPException(415, "send application/json")


def _ts(value: datetime | None) -> int | None:
    return epoch_ms(value) if value else None


@router.get("/strava/status")
def status(session: SessionDep) -> dict[str, Any]:
    auth = strava.auth_info(session)
    webhook = strava.get_setting(session, strava.WEBHOOK_KEY)
    total, detailed, first, last, synced = session.execute(
        select(
            func.count(),
            func.count().filter(Activity.raw["resource_state"].as_integer() >= strava.DETAILED),
            func.min(Activity.start_ts),
            func.max(Activity.start_ts),
            func.max(Activity.fetched_at),
        )
    ).one()
    run = session.scalar(
        select(ImportRun)
        .where(ImportRun.kind == strava_sync.BACKFILL)
        .order_by(ImportRun.started_at.desc())
    )
    paused = strava.budget_wait(jobs.NORMAL)
    return {
        "configured": strava.is_configured(),
        "connected": auth is not None,
        "athlete_name": auth and auth.get("athlete_name"),
        "connected_at": auth and auth.get("connected_at"),
        "webhook": {
            "possible": strava.webhook_possible(),
            "active": bool(
                webhook and webhook.get("callback_url") == strava.webhook_callback_url()
            ),
            "since": webhook and webhook.get("since"),
        },
        "activities": {
            "total": total,
            "detailed": detailed,
            "first": _ts(first),
            "last": _ts(last),
            "last_sync": _ts(synced),
        },
        "backfill": run
        and {
            "started_at": _ts(run.started_at),
            "finished_at": _ts(run.finished_at),
            "counts": run.counts,
        },
        "queue": strava_sync.queue_counts(session),
        "paused_until": _ts(paused),
    }


@router.post("/strava/backfill", dependencies=[Depends(require_json)])
def backfill(session: SessionDep) -> dict[str, Any]:
    if strava.auth_info(session) is None:
        raise HTTPException(409, "connect Strava first")
    run = strava_sync.start_backfill(session)
    return {"started_at": _ts(run.started_at), "counts": run.counts}


@router.post("/strava/webhook", dependencies=[Depends(require_json)])
def setup_webhook(session: SessionDep) -> dict[str, Any]:
    if not strava.webhook_possible():
        raise HTTPException(409, "Strava can only reach the public site (FITNESS_BASE_URL https)")
    try:
        return strava.ensure_webhook(session)
    except (strava.StravaError, httpx.HTTPError) as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/strava/disconnect", dependencies=[Depends(require_json)], status_code=204)
def disconnect(session: SessionDep) -> None:
    """Revoke access at Strava and drop queued Strava work; stored activities stay."""
    strava.disconnect(session)
    session.execute(delete(Job).where(Job.kind.in_(strava_sync.KINDS), Job.status == "queued"))
    session.commit()
