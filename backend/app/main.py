"""FastAPI app: API, webhooks and (later) the built frontend."""

import logging
import os
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import (
    data_api,
    glucose_api,
    health,
    infusion_api,
    insulin_api,
    nightscout,
    notes_api,
    user_settings,
)
from app.auth import require_access

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(title="Glucose & Ride Dashboard", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# Public (own secrets / healthcheck)
app.include_router(health.router)
app.include_router(nightscout.router)
# Private (Cloudflare Access token required)
app.include_router(glucose_api.router)
app.include_router(insulin_api.router)
app.include_router(infusion_api.router)
app.include_router(notes_api.router)
app.include_router(data_api.router)
app.include_router(user_settings.router)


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
        if path.startswith(("api/", "strava/")):
            raise HTTPException(status_code=404)
        file = (FRONTEND_DIST / path).resolve()
        if path and file.is_file() and FRONTEND_DIST.resolve() in file.parents:
            return FileResponse(file)
        return FileResponse(FRONTEND_DIST / "index.html", headers={"Cache-Control": "no-cache"})
