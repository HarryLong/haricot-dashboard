"""FastAPI app: API, webhooks and (later) the built frontend."""

from fastapi import FastAPI

from app import health

app = FastAPI(
    title="Glucose & Ride Dashboard", docs_url="/api/docs", openapi_url="/api/openapi.json"
)
app.include_router(health.router)
