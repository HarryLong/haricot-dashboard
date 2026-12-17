"""Import the old cheese advent calendar spreadsheets (CSV export, one file per year).

Layout: a header row with "Cheese", "Alex", "Harry" and "Comments" columns (others, such
as guest tasters or the averages column, are ignored); then one row per door in day order.
The date column is not used (it mixes M/D, D/M and Excel serial numbers): the day is the
row's position. Rows without a cheese name are skipped (doors not opened yet, the averages
footer). A cell holding a link (anywhere below the doors) becomes that year's calendar URL.

Clean-ups: a trailing two-letter country code in the name ("Taleggio IT") becomes the
origin; the first letter of the name is capitalised; a grade cell with text after the
number ("7 - fromage doux") keeps the number and adds the text to the comment.

Re-running replaces the imported doors (upsert on year + day); other doors stay.

    python -m app.cheese_import <year> <file.csv | ->
    cmd /c "docker compose exec -T app python -m app.cheese_import 2024 - < file.csv"
"""

import csv
import io
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session

from app.cheese_api import DOORS, CheeseIn, set_calendar_url, upsert

ORIGIN_SUFFIX = re.compile(r"^(.*\S)\s+([A-Z]{2})$")
GRADE = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(?:[-–:]\s*)?(.*)$", re.DOTALL)
PEOPLE = {"Alex": "grade_alex", "Harry": "grade_harry"}


class CheeseImportError(ValueError):
    pass


@dataclass
class Parsed:
    doors: dict[int, CheeseIn]
    calendar_url: str | None


def _grade(cell: str, who: str, day: int) -> tuple[float | None, str | None]:
    """(grade, leftover text) from a grade cell."""
    cell = cell.strip()
    if not cell:
        return None, None
    match = GRADE.match(cell)
    if not match:
        return None, cell
    grade = float(match.group(1).replace(",", "."))
    if not 0 <= grade <= 10 or (grade * 2) % 1:
        raise CheeseImportError(f"day {day}: {who}'s grade {cell!r} is not 0–10 in half points")
    return grade, match.group(2).strip() or None


def parse_csv(text: str) -> Parsed:
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿"))))
    header_at = next((i for i, r in enumerate(rows) if "Cheese" in (c.strip() for c in r)), None)
    if header_at is None:
        raise CheeseImportError("no header row with a 'Cheese' column")
    header = [c.strip() for c in rows[header_at]]
    col = {name: header.index(name) for name in ("Cheese", "Comments", *PEOPLE) if name in header}
    if not set(PEOPLE) <= col.keys():
        raise CheeseImportError("header needs 'Alex' and 'Harry' columns")

    def cell(row: list[str], name: str) -> str:
        i = col.get(name)
        return row[i] if i is not None and i < len(row) else ""

    doors: dict[int, CheeseIn] = {}
    calendar_url = None
    body = rows[header_at + 1 :]
    for position, row in enumerate(body[:DOORS], start=1):
        name = cell(row, "Cheese").strip()
        if not name:
            continue
        origin = None
        if match := ORIGIN_SUFFIX.match(name):
            name, origin = match.groups()
        name = name[0].upper() + name[1:]
        comments = [cell(row, "Comments").strip()]
        grades = {}
        for who, field in PEOPLE.items():
            grades[field], extra = _grade(cell(row, who), who, position)
            if extra:
                comments.append(f"{who}: {extra}")
        comment = " · ".join(c for c in comments if c) or None
        doors[position] = CheeseIn(name=name, comment=comment, origin=origin, **grades)
    for row in body[DOORS:]:
        for c in row:
            if c.strip().startswith(("https://", "http://")):
                calendar_url = calendar_url or c.strip()
    return Parsed(doors=doors, calendar_url=calendar_url)


def store(session: Session, year: int, parsed: Parsed) -> dict[str, object]:
    for day, cheese in parsed.doors.items():
        upsert(session, year, day, cheese)
    if parsed.calendar_url:
        set_calendar_url(session, year, parsed.calendar_url)
    return {"year": year, "doors": len(parsed.doors), "calendar_url": parsed.calendar_url}


def main(argv: list[str]) -> int:
    if len(argv) != 3 or not argv[1].isdigit():
        print("usage: python -m app.cheese_import <year> <file.csv | ->", file=sys.stderr)
        return 2
    year = int(argv[1])
    raw = sys.stdin.buffer.read() if argv[2] == "-" else Path(argv[2]).read_bytes()
    parsed = parse_csv(raw.decode("utf-8"))

    from app.db import SessionLocal  # imported here so parsing stays usable without a DB

    with SessionLocal() as session:
        result = store(session, year, parsed)
        session.commit()
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
