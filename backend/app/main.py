"""FastAPI app: API, webhooks and (later) the built frontend."""

import logging

from fastapi import FastAPI

from app import health, nightscout

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(
    title="Glucose & Ride Dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json"
)
app.include_router(health.router)
app.include_router(nightscout.router)
