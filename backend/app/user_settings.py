"""User-editable settings (stored in the `setting` table) and their API.

Kept deliberately small: each setting has a default, validation in the pydantic model, and
one row in `setting` under its key.
"""

from typing import Annotated, Any

from fastapi import Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api_common import private_router
from app.db import get_session
from app.models import Setting

router = private_router()

INFUSION_INTERVAL_KEY = "infusion_set.interval_days"
DEFAULT_INFUSION_INTERVAL_DAYS = 3.0


class UserSettings(BaseModel):
    infusion_set_interval_days: float = Field(DEFAULT_INFUSION_INTERVAL_DAYS, ge=1, le=14)


class UserSettingsUpdate(BaseModel):
    infusion_set_interval_days: float | None = Field(None, ge=1, le=14, multiple_of=0.5)


def _get(session: Session, key: str) -> Any:
    return session.scalar(select(Setting.value).where(Setting.key == key))


def _put(session: Session, key: str, value: Any) -> None:
    stmt = insert(Setting).values(key=key, value=value)
    session.execute(stmt.on_conflict_do_update(index_elements=[Setting.key], set_={"value": value}))


def infusion_interval_days(session: Session) -> float:
    value = _get(session, INFUSION_INTERVAL_KEY)
    return float(value["days"]) if value else DEFAULT_INFUSION_INTERVAL_DAYS


def load(session: Session) -> UserSettings:
    return UserSettings(infusion_set_interval_days=infusion_interval_days(session))


SessionDep = Annotated[Session, Depends(get_session)]


@router.get("/settings")
def get_settings_api(session: SessionDep) -> UserSettings:
    return load(session)


@router.put("/settings")
def put_settings_api(update: UserSettingsUpdate, session: SessionDep) -> UserSettings:
    if update.infusion_set_interval_days is not None:
        _put(session, INFUSION_INTERVAL_KEY, {"days": update.infusion_set_interval_days})
    session.commit()
    return load(session)
