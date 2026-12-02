from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from .readiness import ReadinessChecker, get_readiness_service

router = APIRouter(tags=["health"])


@router.get("/health", summary="Liveness probe")
async def health() -> dict[str, str]:
    """Liveness: the process is up. Checks no dependencies."""
    return {"status": "ok"}


@router.get(
    "/ready",
    summary="Readiness probe",
    responses={503: {"description": "Postgres or Duckling is not responding."}},
)
def ready(service: Annotated[ReadinessChecker, Depends(get_readiness_service)]) -> JSONResponse:
    """Readiness: 200 when Postgres and Duckling respond, otherwise 503 with details."""
    report = service.check()
    status_code = 200 if report.status == "ready" else 503
    return JSONResponse(status_code=status_code, content=report.model_dump(mode="json"))
