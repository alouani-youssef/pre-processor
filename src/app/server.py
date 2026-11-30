from fastapi import FastAPI

from .routes import router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(title="pre-processor")
    application.include_router(router)
    return application


app = create_app()
