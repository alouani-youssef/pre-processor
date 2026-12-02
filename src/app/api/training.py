"""REST endpoint for coordinated use-case model training."""

from fastapi import APIRouter, HTTPException

from app.training.service import TrainingError, run_training
from settings import get_settings

from .schemas import TrainingRequest, TrainingResponse

router = APIRouter(prefix="/v1", tags=["training"])


@router.post("/training", response_model=TrainingResponse)
def train(body: TrainingRequest) -> TrainingResponse:
    """Train classifiers and slots, reusing a version when training inputs are unchanged."""
    try:
        result = run_training(
            settings=get_settings(),
            use_case_name=body.use_case,
            version=body.version,
            language=body.language,
        )
    except TrainingError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return TrainingResponse(
        model_version=result.version,
        trained=result.trained,
        training_fingerprint=result.fingerprint,
    )
