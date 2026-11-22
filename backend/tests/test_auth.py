"""Cloudflare Access token check on private endpoints."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app import auth

PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
ISSUER = "https://test.cloudflareaccess.com"
VIA_CLOUDFLARE = {"cf-ray": "8abc123-ZRH"}


class FakeJwks:
    """Stands in for PyJWKClient: always returns our test public key."""

    def get_signing_key_from_jwt(self, token):
        return type("Key", (), {"key": PRIVATE_KEY.public_key()})()


@pytest.fixture(autouse=True)
def fake_jwks(monkeypatch):
    monkeypatch.setattr(auth, "jwks_client", lambda team_domain: FakeJwks())


def token(key=PRIVATE_KEY, **overrides) -> str:
    now = datetime.now(UTC)
    claims = {
        "aud": ["test-aud"],
        "iss": ISSUER,
        "email": "me@example.com",
        "iat": now,
        "exp": now + timedelta(hours=1),
    } | overrides
    return jwt.encode(claims, key, algorithm="RS256")


def get(client, headers):
    return client.get("/api/glucose/latest", headers=headers)


def test_local_request_without_cloudflare_is_allowed_in_dev(client):
    assert get(client, {}).status_code == 200


def test_via_cloudflare_without_token_is_403(client):
    assert get(client, VIA_CLOUDFLARE).status_code == 403


def test_valid_token_is_accepted(client):
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token()})
    assert r.status_code == 200


def test_email_comparison_ignores_case(client):
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token(email="Me@Example.com")})
    assert r.status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        {"aud": ["other-app"]},
        {"iss": "https://evil.cloudflareaccess.com"},
        {"email": "someone@else.com"},
        {"exp": datetime.now(UTC) - timedelta(minutes=5)},
    ],
)
def test_bad_claims_are_rejected(client, bad):
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token(**bad)})
    assert r.status_code == 403


def test_several_access_applications(client, monkeypatch):
    # diabetes.* and fitness.* may sit in different Access applications (different AUDs).
    monkeypatch.setattr(auth.get_settings(), "cf_access_aud", "aud-diabetes, aud-fitness")
    for aud in ("aud-diabetes", "aud-fitness"):
        r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token(aud=[aud])})
        assert r.status_code == 200
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token(aud=["aud-other"])})
    assert r.status_code == 403


def test_token_signed_with_another_key_is_rejected(client):
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token(key=OTHER_KEY)})
    assert r.status_code == 403


def test_garbage_token_is_rejected(client):
    assert get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": "x.y.z"}).status_code == 403


def test_local_requests_need_token_when_not_allowed(client, monkeypatch):
    monkeypatch.setattr(auth.get_settings(), "allow_local_without_access", False)
    assert get(client, {}).status_code == 403


def test_missing_configuration_fails_closed(client, monkeypatch):
    monkeypatch.setattr(auth.get_settings(), "cf_access_aud", "")
    r = get(client, {**VIA_CLOUDFLARE, "cf-access-jwt-assertion": token()})
    assert r.status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/api/glucose?from=2026-11-01T00:00:00Z&to=2026-11-02T00:00:00Z",
        "/api/metrics?from=2026-11-01T00:00:00Z&to=2026-11-02T00:00:00Z",
        "/api/agp?from=2026-11-01T00:00:00Z&to=2026-11-02T00:00:00Z",
        "/api/insulin?from=2026-11-01T00:00:00Z&to=2026-11-02T00:00:00Z",
        "/api/openapi.json",
        "/api/infusion-sets/status",
        "/api/infusion-sets?from=2026-11-01T00:00:00Z&to=2026-11-02T00:00:00Z",
        "/api/settings",
        "/api/notes",
        "/api/import/runs",
        "/api/data/summary",
    ],
)
def test_all_private_endpoints_are_protected(client, path):
    assert client.get(path, headers=VIA_CLOUDFLARE).status_code == 403


def test_private_writes_are_protected(client):
    assert client.post("/api/infusion-sets", json={}, headers=VIA_CLOUDFLARE).status_code == 403
    assert client.delete("/api/infusion-sets/1", headers=VIA_CLOUDFLARE).status_code == 403
    r = client.patch("/api/infusion-sets/1", json={"note": "x"}, headers=VIA_CLOUDFLARE)
    assert r.status_code == 403
    r = client.put("/api/settings", json={"infusion_set_interval_days": 3}, headers=VIA_CLOUDFLARE)
    assert r.status_code == 403
    assert client.post("/api/notes", json={"text": "x"}, headers=VIA_CLOUDFLARE).status_code == 403
    r = client.patch("/api/notes/1", json={"text": "x"}, headers=VIA_CLOUDFLARE)
    assert r.status_code == 403
    assert client.delete("/api/notes/1", headers=VIA_CLOUDFLARE).status_code == 403
    r = client.post(
        "/api/import/glooko",
        content=b"PK",
        headers={**VIA_CLOUDFLARE, "Content-Type": "application/zip"},
    )
    assert r.status_code == 403


def test_public_endpoints_stay_public(client):
    assert client.get("/api/health", headers=VIA_CLOUDFLARE).status_code == 200
    r = client.post("/api/v1/entries", json=[], headers=VIA_CLOUDFLARE)
    assert r.status_code == 401  # reaches the app's own api-secret check
