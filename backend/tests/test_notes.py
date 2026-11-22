"""Free-text notes."""

from datetime import UTC, datetime, timedelta

import pytest

NOW = datetime.now(UTC).replace(microsecond=0)


def iso(ts: datetime) -> str:
    return ts.isoformat().replace("+00:00", "Z")


def test_add_now_and_list(client):
    r = client.post("/api/notes", json={"text": "  Ran 10 km, forgot to lower basal  "})
    assert r.status_code == 201
    note = r.json()
    assert note["text"] == "Ran 10 km, forgot to lower basal"
    assert abs(note["ts"] / 1000 - NOW.timestamp()) < 60
    assert client.get("/api/notes").json() == [note]


def test_backdated_note_and_window(client):
    old = NOW - timedelta(days=3)
    client.post("/api/notes", json={"ts": iso(old), "text": "sick"})
    client.post("/api/notes", json={"text": "today"})
    r = client.get(
        f"/api/notes?from={iso(NOW - timedelta(days=1))}&to={iso(NOW + timedelta(hours=1))}"
    )
    assert [n["text"] for n in r.json()] == ["today"]
    assert [n["text"] for n in client.get("/api/notes").json()] == ["sick", "today"]


@pytest.mark.parametrize("text", ["", "   ", "x" * 501])
def test_invalid_text(client, text):
    assert client.post("/api/notes", json={"text": text}).status_code == 422


def test_future_refused(client):
    r = client.post("/api/notes", json={"ts": iso(NOW + timedelta(hours=1)), "text": "x"})
    assert r.status_code == 422


def test_edit_and_delete(client):
    note = client.post("/api/notes", json={"text": "first"}).json()
    url = f"/api/notes/{note['id']}"
    new_ts = NOW - timedelta(hours=2)
    r = client.patch(url, json={"text": "changed", "ts": iso(new_ts)})
    assert r.status_code == 200
    assert r.json() == {"id": note["id"], "ts": int(new_ts.timestamp() * 1000), "text": "changed"}
    assert client.patch(url, json={"text": " "}).status_code == 422
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    assert client.patch(url, json={"text": "x"}).status_code == 404


def test_only_one_of_from_to(client):
    assert client.get(f"/api/notes?to={iso(NOW)}").status_code == 422
