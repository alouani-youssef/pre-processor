from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from settings import get_settings

from .persistence.db import create_db_engine
from .readiness import ReadinessService
from .routes import router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_db_engine(settings)  # connects lazily: startup never needs Postgres up
    client = httpx.Client(timeout=settings.duckling_timeout_seconds)
    readiness = ReadinessService(engine, client, settings.duckling_url)
    app.state.readiness = readiness
    try:
        yield
    finally:
        readiness.close()
        client.close()
        engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(title="pre-processor", lifespan=lifespan)
    application.include_router(router)
    return application


app = create_app()
