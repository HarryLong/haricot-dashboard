"""FastAPI app: API, webhooks and (later) the built frontend."""

import logging

from fastapi import Depends, FastAPI
from fastapi.middleware.gzip import GZipMiddleware

from app import glucose_api, health, insulin_api, nightscout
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


@app.get("/api/openapi.json", include_in_schema=False, dependencies=[Depends(require_access)])
def openapi() -> dict:
    return app.openapi()
