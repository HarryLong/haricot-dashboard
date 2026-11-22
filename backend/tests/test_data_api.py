"""Data page API: Glooko upload, import history, data summary."""

from datetime import UTC, datetime, timedelta

from app.models import GlucoseReading
from tests.test_glooko import sample_export

ZIP = {"Content-Type": "application/zip"}


def test_upload_glooko_zip(client, session):
    r = client.post("/api/import/glooko?filename=export.zip", content=sample_export(), headers=ZIP)
    assert r.status_code == 200
    body = r.json()
    assert body["error"] is None and body["finished_at"] is not None
    assert body["counts"]["file"] == "export.zip"
    assert body["counts"]["glucose"]["new"] == 3
    assert body["counts"]["bolus"]["new"] == 2


def test_windows_zip_content_type_accepted(client):
    headers = {"Content-Type": "application/x-zip-compressed"}
    assert (
        client.post("/api/import/glooko", content=sample_export(), headers=headers).status_code
        == 200
    )


def test_form_or_other_content_types_refused(client):
    # A cross-site HTML form can only send form/text types: those never reach the importer.
    r = client.post("/api/import/glooko", files={"file": ("x.zip", sample_export())})
    assert r.status_code == 415
    r = client.post("/api/import/glooko", content=b"x", headers={"Content-Type": "text/plain"})
    assert r.status_code == 415


def test_not_a_zip_is_422_and_logged(client):
    r = client.post("/api/import/glooko?filename=bad.zip", content=b"not a zip", headers=ZIP)
    assert r.status_code == 422
    assert "not a zip" in r.json()["detail"]
    runs = client.get("/api/import/runs").json()
    assert runs[0]["error"] and runs[0]["counts"] == {"file": "bad.zip"}


def test_empty_upload(client):
    assert client.post("/api/import/glooko", content=b"", headers=ZIP).status_code == 422


def test_too_large(client, monkeypatch):
    from app import data_api

    monkeypatch.setattr(data_api, "MAX_UPLOAD_BYTES", 100)
    r = client.post("/api/import/glooko", content=sample_export(), headers=ZIP)
    assert r.status_code == 413


def test_runs_newest_first(client):
    client.post("/api/import/glooko?filename=one.zip", content=sample_export(), headers=ZIP)
    client.post("/api/import/glooko?filename=two.zip", content=sample_export(), headers=ZIP)
    runs = client.get("/api/import/runs").json()
    assert [r["counts"]["file"] for r in runs] == ["two.zip", "one.zip"]


def test_summary_spans_and_gaps(client, session):
    client.post("/api/import/glooko", content=sample_export(), headers=ZIP)
    now = datetime.now(UTC).replace(microsecond=0)
    # GDH: readings 2 h ago and 1 h ago (60-min gap), then nothing for an hour (ongoing gap)
    session.add_all(
        [
            GlucoseReading(ts=now - timedelta(hours=2), mgdl=100, source="gdh"),
            GlucoseReading(ts=now - timedelta(hours=1), mgdl=110, source="gdh"),
        ]
    )
    session.commit()
    body = client.get("/api/data/summary").json()
    assert body["glucose_glooko"]["count"] == 3
    assert body["glucose_gdh"]["count"] == 2
    assert body["boluses"]["count"] == 2
    assert body["daily_totals"] == {"count": 1, "first": "2026-10-24", "last": "2026-10-24"}
    assert 3500 < body["last_reading_age_s"] < 3700
    assert [g["minutes"] for g in body["gaps_7d"]] == [60, 60]
    assert body["gaps_7d"][0]["to"] is None  # ongoing
