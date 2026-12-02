"""REST endpoint for coordinated use-case model training."""

from fastapi import APIRouter, FastAPI, HTTPException, Request

from app.inference.store import ModelStore, refresh_use_case
from app.training.service import TrainingError, run_training
from app.use_cases.catalog import load_registered_use_case
from settings import Settings, get_settings

from .schemas import TrainingRequest, TrainingResponse

router = APIRouter(prefix="/v1", tags=["training"])


def _refresh_served_models(app: FastAPI, settings: Settings, use_case_name: str) -> None:
    """Rescan the trained use case so new versions are served without a restart."""
    store: ModelStore | None = getattr(app.state, "model_store", None)
    if store is None:
        return
    use_case = load_registered_use_case(settings.use_cases_dir, use_case_name)
    refresh_use_case(store, settings, use_case, getattr(app.state, "db_engine", None))
    readiness = getattr(app.state, "readiness", None)
    if readiness is not None and hasattr(readiness, "update_static"):
        readiness.update_static(
            {**getattr(app.state, "language_statuses", {}), **store.statuses()}
        )


@router.post("/training", response_model=TrainingResponse)
def train(body: TrainingRequest, request: Request) -> TrainingResponse:
    """Train classifiers and slots, reusing a version when training inputs are unchanged."""
    settings = get_settings()
    try:
        result = run_training(
            settings=settings,
            use_case_name=body.use_case,
            version=body.version,
            language=body.language,
        )
    except TrainingError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    _refresh_served_models(request.app, settings, body.use_case)
    return TrainingResponse(
        model_version=result.version,
        trained=result.trained,
        training_fingerprint=result.fingerprint,
    )
