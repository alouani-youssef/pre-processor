"""Read-only Studio endpoints: use-case ontology and datasets."""

from fastapi import APIRouter, HTTPException, status

from app.api.docs import error_responses
from app.api.schemas import UseCaseDetailResponse
from app.core.contracts import UseCase
from app.core.exceptions import UseCaseValidationError
from app.datasets.registry import file_checksum
from app.use_cases.catalog import (
    UseCaseNameMismatchError,
    UseCaseNotFoundError,
    dataset_availability,
    load_registered_use_case,
    use_case_def_path,
)
from settings import get_settings

router = APIRouter(prefix="/v1", tags=["studio"])


def _load_use_case(name: str) -> UseCase:
    """Load a registered use case, mapping failures to 404 (unknown) or 422 (invalid)."""
    try:
        return load_registered_use_case(get_settings().use_cases_dir, name)
    except UseCaseNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "registered use case not found") from exc
    except (UseCaseValidationError, UseCaseNameMismatchError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc


@router.get(
    "/use-cases/{name}",
    summary="Get a use case's ontology",
    responses=error_responses(404),
)
def use_case_detail(name: str) -> UseCaseDetailResponse:
    """The use case's ontology, a revision hash of its `def.yaml`, and dataset availability."""
    use_case = _load_use_case(name)
    use_cases_dir = get_settings().use_cases_dir
    revision = file_checksum(use_case_def_path(use_cases_dir, name))
    return UseCaseDetailResponse(
        name=use_case.name,
        ontology_version=use_case.version,
        revision=revision,
        ontology=use_case.model_dump(mode="json"),
        datasets=dataset_availability(use_cases_dir, use_case),
    )
