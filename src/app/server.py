from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version

import httpx
from fastapi import FastAPI

from settings import get_settings

from .api.docs import API_DESCRIPTION, OPENAPI_TAGS
from .api.studio import router as studio_router
from .api.training import refresh_served_models
from .api.training import router as training_router
from .api.v1 import router as v1_router
from .inference import load_model_store
from .language_services import load_language_services
from .persistence.db import create_db_engine
from .readiness import ReadinessService
from .routes import router
from .training.jobs import TrainingJobs
from .ui import mount_ui


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    engine = create_db_engine(settings)  # connects lazily: startup never needs Postgres up
    client = httpx.Client(timeout=settings.duckling_timeout_seconds)
    language = load_language_services(settings)  # a failed model is reported, never fatal
    app.state.language_detector = language.detector
    app.state.text_processor = language.processor
    model_store, inference_statuses = load_model_store(
        settings, client=client, detector=language.detector, db_engine=engine
    )
    app.state.model_store = model_store
    # Kept so POST /v1/training can reload the store without a restart.
    app.state.http_client = client
    app.state.db_engine = engine
    app.state.language_statuses = language.statuses
    readiness = ReadinessService(
        engine,
        client,
        settings.duckling_url,
        static={**language.statuses, **inference_statuses},
    )
    app.state.readiness = readiness
    training_jobs = TrainingJobs(
        settings, on_trained=lambda uc: refresh_served_models(app, settings, uc)
    )
    training_jobs.recover_interrupted()  # fail stopped training, re-queue evaluations
    app.state.training_jobs = training_jobs
    try:
        yield
    finally:
        training_jobs.shutdown()
        readiness.close()
        client.close()
        engine.dispose()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title="pre-processor",
        version=version("app"),
        description=API_DESCRIPTION,
        openapi_tags=OPENAPI_TAGS,
        lifespan=lifespan,
    )
    application.include_router(router)
    application.include_router(v1_router)
    application.include_router(training_router)
    application.include_router(studio_router)
    mount_ui(application, get_settings().ui_dist_dir)
    return application


app = create_app()
