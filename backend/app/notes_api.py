"""Free-text notes: list (window or all), add, edit, delete."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_common import epoch_ms, private_router, window
from app.db import get_session
from app.models import Note

router = private_router()

MAX_FUTURE = timedelta(minutes=5)
MAX_LENGTH = 500

SessionDep = Annotated[Session, Depends(get_session)]


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("note text is empty")
    return value


class NoteIn(BaseModel):
    ts: datetime | None = None  # default: now
    text: str = Field(max_length=MAX_LENGTH)

    _clean = field_validator("text")(_clean_text)


class NoteUpdate(BaseModel):
    ts: datetime | None = None
    text: str | None = Field(None, max_length=MAX_LENGTH)

    _clean = field_validator("text")(_clean_text)


def _out(note: Note) -> dict[str, Any]:
    return {"id": note.id, "ts": epoch_ms(note.ts), "text": note.text}


def _checked_ts(ts: datetime) -> datetime:
    ts = ts if ts.tzinfo else ts.replace(tzinfo=UTC)
    if ts > datetime.now(UTC) + MAX_FUTURE:
        raise HTTPException(status_code=422, detail="time is in the future")
    return ts


@router.get("/notes")
def list_notes(
    session: SessionDep,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: datetime | None = None,
) -> list[dict[str, Any]]:
    """Notes in [from, to), oldest first; all notes when no window is given."""
    query = select(Note).order_by(Note.ts)
    if from_ is not None or to is not None:
        if from_ is None or to is None:
            raise HTTPException(status_code=422, detail="give both 'from' and 'to', or neither")
        start, end = window(from_, to)
        query = query.where(Note.ts >= start, Note.ts < end)
    return [_out(n) for n in session.scalars(query)]


@router.post("/notes", status_code=201)
def add_note(body: NoteIn, session: SessionDep) -> dict[str, Any]:
    note = Note(ts=_checked_ts(body.ts or datetime.now(UTC)), text=body.text)
    session.add(note)
    session.commit()
    return _out(note)


@router.patch("/notes/{note_id}")
def update_note(note_id: int, body: NoteUpdate, session: SessionDep) -> dict[str, Any]:
    note = session.get(Note, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="not found")
    if body.ts is not None:
        note.ts = _checked_ts(body.ts)
    if body.text is not None:
        note.text = body.text
    session.commit()
    return _out(note)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, session: SessionDep) -> Response:
    note = session.get(Note, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="not found")
    session.delete(note)
    session.commit()
    return Response(status_code=204)
