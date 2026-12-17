"""FastAPI app: API, webhooks and (later) the built frontend."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Route

from app import (
    cheese_api,
    data_api,
    glucose_api,
    health,
    infusion_api,
    insulin_api,
    mcp_server,
    nightscout,
    notes_api,
    strava_api,
    user_settings,
)
from app.auth import require_access

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with mcp_server.lifespan():
        yield


app = FastAPI(title="Haricot", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Public (own secrets / healthcheck)
app.include_router(health.router)
app.include_router(nightscout.router)
app.include_router(strava_api.webhook_router)
# Private (Cloudflare Access token required)
app.include_router(strava_api.browser_router)
app.include_router(strava_api.router)
app.include_router(glucose_api.router)
app.include_router(insulin_api.router)
app.include_router(infusion_api.router)
app.include_router(notes_api.router)
app.include_router(data_api.router)
app.include_router(user_settings.router)
app.include_router(cheese_api.router)
# MCP server for AI agents (Access JWT checked inside; Access Managed OAuth in front).
app.router.routes.append(Route("/mcp", mcp_server.Endpoint(), methods=["GET", "POST", "DELETE"]))


# Splash/title-bar colour of the installed app per side (the dark page colour of its theme).
BACKGROUND = {"diabetes": "#0d0d0d", "fitness": "#0d0d0d", "cheese": "#15110d"}


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest(request: Request) -> JSONResponse:
    """Web app manifest: lets the phone install the dashboard as a full-screen app.

    Named after the side the hostname serves (as frontend/src/site.ts decides). Holds no
    data; Cloudflare Access still guards it (index.html fetches it with credentials).
    """
    hostname = request.url.hostname or ""
    side = next((s for s in ("fitness", "cheese") if hostname.startswith(f"{s}.")), "diabetes")
    return JSONResponse(
        {
            "id": "/",
            "name": side.capitalize(),
            "short_name": side.capitalize(),
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": BACKGROUND[side],
            "theme_color": BACKGROUND[side],
            "icons": [
                {
                    "src": f"/icons/{side}-{size}.png",
                    "sizes": f"{size}x{size}",
                    "type": "image/png",
                    "purpose": purpose,
                }
                for size in (192, 512)
                for purpose in ("any", "maskable")
            ],
        },
        media_type="application/manifest+json",
    )


@app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(require_access)])
def openapi() -> dict:
    return app.openapi()


# Built frontend (Vue SPA). It holds no data itself: everything comes from the private API.
# Registered last so API routes win; unknown /api/... paths stay 404 instead of the SPA.
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", "/app/frontend_dist"))

if (FRONTEND_DIST / "index.html").is_file():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "strava/", "mcp")):
            raise HTTPException(status_code=404)
        file = (FRONTEND_DIST / path).resolve()
        if path and file.is_file() and FRONTEND_DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
