"""Cheese advent calendar: API and spreadsheet import."""

import pytest

from app.cheese_import import CheeseImportError, parse_csv, store

GOUDA = {"name": "  Gouda ", "grade_alex": 7.5, "grade_harry": 6, "comment": " ", "origin": "NL"}


def test_open_edit_and_close_a_door(client):
    r = client.put("/api/cheese/2026/3", json=GOUDA)
    assert r.status_code == 200
    door = r.json()
    assert {k: door[k] for k in ("year", "day", "name", "grade_alex", "grade_harry")} == {
        "year": 2026,
        "day": 3,
        "name": "Gouda",
        "grade_alex": 7.5,
        "grade_harry": 6.0,
    }
    assert door["comment"] is None and door["origin"] == "NL"

    # Replacing the entry: grades may be cleared (not tasted yet).
    r = client.put("/api/cheese/2026/3", json={"name": "Old Gouda", "comment": "nutty"})
    assert r.json()["grade_alex"] is None and r.json()["comment"] == "nutty"

    listing = client.get("/api/cheese").json()
    assert [(c["year"], c["day"], c["name"]) for c in listing["cheeses"]] == [
        (2026, 3, "Old Gouda")
    ]
    assert client.delete("/api/cheese/2026/3").status_code == 204
    assert client.delete("/api/cheese/2026/3").status_code == 404
    assert client.get("/api/cheese").json()["cheeses"] == []


def test_list_is_sorted_by_year_and_day(client):
    for year, day in [(2025, 2), (2024, 24), (2025, 1)]:
        client.put(f"/api/cheese/{year}/{day}", json={"name": f"c{year}{day}"})
    cheeses = client.get("/api/cheese").json()["cheeses"]
    assert [(c["year"], c["day"]) for c in cheeses] == [(2024, 24), (2025, 1), (2025, 2)]


@pytest.mark.parametrize(
    "path, body",
    [
        ("/api/cheese/2026/0", {"name": "x"}),
        ("/api/cheese/2026/25", {"name": "x"}),
        ("/api/cheese/1999/1", {"name": "x"}),
        ("/api/cheese/2026/1", {"name": "  "}),
        ("/api/cheese/2026/1", {"name": "x" * 101}),
        ("/api/cheese/2026/1", {"name": "x", "grade_alex": 10.5}),
        ("/api/cheese/2026/1", {"name": "x", "grade_harry": -1}),
        ("/api/cheese/2026/1", {"name": "x", "grade_harry": 7.25}),
    ],
)
def test_invalid(client, path, body):
    assert client.put(path, json=body).status_code == 422


def test_calendar_url(client):
    r = client.put("/api/cheese/calendars/2025", json={"url": "https://example.ch/2025"})
    assert r.json() == {"2025": "https://example.ch/2025"}
    client.put("/api/cheese/calendars/2024", json={"url": "https://example.ch/2024"})
    client.put("/api/cheese/calendars/2025", json={"url": ""})
    assert client.get("/api/cheese").json()["calendar_urls"] == {"2024": "https://example.ch/2024"}
    assert client.put("/api/cheese/calendars/2025", json={"url": "javascript:x"}).status_code == 422


SHEET_2024 = (
    ",Cheese,Sara,Viktor,Alex,Harry,Comments\n"
    '12/1/2024,Camembert de bufflone IT,9,"7 - fromage doux",9,9,\n'
    '12/2/2024,pecorino IT,5,9.5,7,"6 - salty",nice\n'
    "12/3/2024,Ghisoni (corse),dont remember,,,7.5,\n"
    ",,,,7.458333333,7.6875,\n"
)
SHEET_2026 = (
    ",Cheese,Alex,Harry,Comments\n"
    "12/1/2026,Munster,8,7,\n"
    "46358,,,,\n"
    "46359,Le ptit roc,6,5,\n" + "46360,,,,\n" * 21 + ",,5.75,7.6875,\n"
    ",https://shop.example/calendrier-2026,,,\n"
)


def test_parse_sheet_cleans_up():
    parsed = parse_csv(SHEET_2024)
    assert sorted(parsed.doors) == [1, 2, 3]
    camembert, pecorino, ghisoni = (parsed.doors[d] for d in (1, 2, 3))
    assert (camembert.name, camembert.origin, camembert.grade_alex) == (
        "Camembert de bufflone",
        "IT",
        9,
    )
    assert camembert.comment is None  # guest tasters' text is ignored
    assert (pecorino.name, pecorino.grade_harry) == ("Pecorino", 6)
    assert pecorino.comment == "nice · Harry: salty"
    assert (ghisoni.name, ghisoni.origin, ghisoni.grade_alex, ghisoni.grade_harry) == (
        "Ghisoni (corse)",
        None,
        None,
        7.5,
    )


def test_parse_sheet_day_is_row_position_and_link_is_found():
    parsed = parse_csv(SHEET_2026)
    assert sorted(parsed.doors) == [1, 3]
    assert parsed.calendar_url == "https://shop.example/calendrier-2026"


def test_parse_rejects_bad_sheets():
    with pytest.raises(CheeseImportError):
        parse_csv("a,b\n1,2\n")
    with pytest.raises(CheeseImportError):
        parse_csv(",Cheese,Alex,Harry\n1,Brie,11,5\n")


def test_import_twice_updates(client, session):
    store(session, 2026, parse_csv(SHEET_2026))
    session.commit()
    store(session, 2026, parse_csv(SHEET_2026.replace("Munster,8", "Munster,9")))
    session.commit()
    body = client.get("/api/cheese").json()
    assert [(c["day"], c["grade_alex"]) for c in body["cheeses"]] == [(1, 9.0), (3, 6.0)]
    assert body["calendar_urls"] == {"2026": "https://shop.example/calendrier-2026"}
