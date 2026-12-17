"""Cheese advent calendar (cheese.haricot.dev): one door per day, 1–24 December.

The data is tiny (24 cheeses a year), so the list endpoint returns everything and the
frontend filters, sorts and computes averages itself. A door is "opened" when its row
exists; grades are optional (0–10 in half points), one per person.
"""

from typing import Annotated, Any

from fastapi import Depends, HTTPException, Path, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.api_common import epoch_ms, num, private_router
from app.db import get_session
from app.models import Cheese, Setting

router = private_router()

SessionDep = Annotated[Session, Depends(get_session)]
Year = Annotated[int, Path(ge=2000, le=2100)]
Day = Annotated[int, Path(ge=1, le=24)]
Grade = Annotated[float | None, Field(None, ge=0, le=10, multiple_of=0.5)]

DOORS = 24
NAME_MAX = 100
COMMENT_MAX = 1000
ORIGIN_MAX = 40
URL_MAX = 500
# {"2025": "https://…"}: where each year's calendar came from.
CALENDAR_URLS_KEY = "cheese.calendar_urls"


def _optional_text(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


class CheeseIn(BaseModel):
    name: str = Field(max_length=NAME_MAX)
    grade_alex: Grade
    grade_harry: Grade
    comment: str | None = Field(None, max_length=COMMENT_MAX)
    origin: str | None = Field(None, max_length=ORIGIN_MAX)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name is empty")
        return value

    _optional = field_validator("comment", "origin")(_optional_text)


class CalendarIn(BaseModel):
    url: str | None = Field(None, max_length=URL_MAX)

    @field_validator("url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        value = _optional_text(value)
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("url must start with https://")
        return value


def out(cheese: Cheese) -> dict[str, Any]:
    return {
        "year": cheese.year,
        "day": cheese.day,
        "name": cheese.name,
        "grade_alex": num(cheese.grade_alex),
        "grade_harry": num(cheese.grade_harry),
        "comment": cheese.comment,
        "origin": cheese.origin,
        "updated_at": epoch_ms(cheese.updated_at),
    }


def calendar_urls(session: Session) -> dict[str, str]:
    return session.scalar(select(Setting.value).where(Setting.key == CALENDAR_URLS_KEY)) or {}


def set_calendar_url(session: Session, year: int, url: str | None) -> dict[str, str]:
    urls = {k: v for k, v in calendar_urls(session).items() if k != str(year)}
    if url:
        urls[str(year)] = url
    urls = dict(sorted(urls.items()))
    stmt = insert(Setting).values(key=CALENDAR_URLS_KEY, value=urls)
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[Setting.key], set_={"value": urls, "updated_at": func.now()}
        )
    )
    return urls


def upsert(session: Session, year: int, day: int, body: CheeseIn) -> Cheese:
    values = body.model_dump()
    stmt = insert(Cheese).values(year=year, day=day, **values)
    stmt = stmt.on_conflict_do_update(
        constraint="uq_cheese_year_day", set_={**values, "updated_at": func.now()}
    )
    session.execute(stmt)
    return session.scalars(
        select(Cheese)
        .where(Cheese.year == year, Cheese.day == day)
        .execution_options(populate_existing=True)
    ).one()


@router.get("/cheese")
def list_cheeses(session: SessionDep) -> dict[str, Any]:
    """Every cheese of every year (by year, then day) and each year's calendar link."""
    cheeses = session.scalars(select(Cheese).order_by(Cheese.year, Cheese.day))
    return {"cheeses": [out(c) for c in cheeses], "calendar_urls": calendar_urls(session)}


# Registered before /cheese/{year}/{day} so "calendars" is never taken for a year.
@router.put("/cheese/calendars/{year}")
def put_calendar(year: Year, body: CalendarIn, session: SessionDep) -> dict[str, str]:
    """Set (or clear, with an empty url) where a year's calendar came from."""
    urls = set_calendar_url(session, year, body.url)
    session.commit()
    return urls


@router.put("/cheese/{year}/{day}")
def put_cheese(year: Year, day: Day, body: CheeseIn, session: SessionDep) -> dict[str, Any]:
    """Open a door, or edit it: the whole entry is replaced."""
    cheese = upsert(session, year, day, body)
    session.commit()
    return out(cheese)


@router.delete("/cheese/{year}/{day}", status_code=204)
def delete_cheese(year: Year, day: Day, session: SessionDep) -> Response:
    """Close a door again (mistakes)."""
    cheese = session.scalars(select(Cheese).where(Cheese.year == year, Cheese.day == day)).first()
    if cheese is None:
        raise HTTPException(status_code=404, detail="not found")
    session.delete(cheese)
    session.commit()
    return Response(status_code=204)
