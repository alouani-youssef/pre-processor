"""REST endpoint for coordinated use-case model training."""

from fastapi import APIRouter, FastAPI, HTTPException, Request

from app.inference.store import load_model_store
from app.training.service import TrainingError, run_training
from settings import Settings, get_settings

from .schemas import TrainingRequest, TrainingResponse

router = APIRouter(prefix="/v1", tags=["training"])


def _serves_use_case(settings: Settings, use_case_dir_name: str) -> bool:
    trained = (settings.use_cases_dir / use_case_dir_name / "def.yaml").resolve()
    return trained == settings.use_case_path.resolve()


def _reload_model_store(app: FastAPI, settings: Settings) -> None:
    """Swap in a freshly loaded store so new artifacts are served without a restart."""
    store, statuses = load_model_store(
        settings,
        client=getattr(app.state, "http_client", None),  # type: ignore[arg-type]
        detector=getattr(app.state, "language_detector", None),
        db_engine=getattr(app.state, "db_engine", None),
    )
    app.state.model_store = store
    readiness = getattr(app.state, "readiness", None)
    if readiness is not None and hasattr(readiness, "update_static"):
        readiness.update_static({**getattr(app.state, "language_statuses", {}), **statuses})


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
    if _serves_use_case(settings, body.use_case):
        _reload_model_store(request.app, settings)
    return TrainingResponse(
        model_version=result.version,
        trained=result.trained,
        training_fingerprint=result.fingerprint,
    )
