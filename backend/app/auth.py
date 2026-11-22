"""Cloudflare Access token check for private endpoints (defence in depth).

Cloudflare Access already blocks unauthenticated visitors at the edge. This check makes a
broken or deleted Access policy fail closed: every request Access lets through carries a
signed JWT in the `Cf-Access-Jwt-Assertion` header, which we verify against the team's
public keys (RS256), the application's AUD tag and, optionally, the allowed email.

Requests that did not come through Cloudflare at all (no `CF-Ray` header) can only come from
the host itself, because the app port is bound to 127.0.0.1. They are accepted only when
ALLOW_LOCAL_WITHOUT_ACCESS is set (dev compose file: Vite dev server, curl).

Not applied to: /api/v1/entries and /strava/webhook (own secrets, Access bypass) and
/api/health (Docker healthcheck from inside the container).
"""

import logging
from functools import lru_cache

import jwt
from fastapi import HTTPException, Request

from app.config import get_settings

CERTS_PATH = "/cdn-cgi/access/certs"
log = logging.getLogger(__name__)


@lru_cache
def jwks_client(team_domain: str) -> jwt.PyJWKClient:
    # Keys are cached in memory and refetched when an unknown key id appears.
    return jwt.PyJWKClient(f"https://{team_domain}{CERTS_PATH}", cache_jwk_set=True, lifespan=3600)


def _deny(detail: str) -> HTTPException:
    return HTTPException(status_code=403, detail=detail)


def require_access(request: Request) -> str | None:
    """FastAPI dependency. Returns the authenticated email (None for allowed local requests)."""
    settings = get_settings()
    if "cf-ray" not in request.headers and settings.allow_local_without_access:
        return None

    token = request.headers.get("cf-access-jwt-assertion")
    if not token:
        raise _deny("Cloudflare Access token missing")
    audiences = [a.strip() for a in settings.cf_access_aud.split(",") if a.strip()]
    if not settings.cf_access_team_domain or not audiences:
        log.warning(
            "Access token check not configured: set CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD"
        )
        raise _deny("Cloudflare Access check not configured")

    try:
        key = jwks_client(settings.cf_access_team_domain).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=audiences,  # the token's aud must match one of them
            issuer=f"https://{settings.cf_access_team_domain}",
        )
    except jwt.PyJWTError as exc:
        # e.g. "Audience doesn't match" (wrong CF_ACCESS_AUD) or "Invalid issuer".
        log.warning("Access token rejected: %s: %s", type(exc).__name__, exc)
        raise _deny("invalid Cloudflare Access token") from exc

    email = str(claims.get("email", ""))
    if settings.allowed_email and email.lower() != settings.allowed_email.strip().lower():
        log.warning("Access token for %r rejected: not ALLOWED_EMAIL", email)
        raise _deny("user not allowed")
    return email
