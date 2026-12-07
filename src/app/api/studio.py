"""Read-only Studio endpoints: use-case ontology and datasets."""

import re
from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException, Query, Request, status

from app.api.dataset_index import (
    DatasetFilters,
    DatasetNotFound,
    DatasetUnreadable,
    load_dataset_index,
    query_dataset,
)
from app.api.docs import error_responses
from app.api.schemas import (
    DatasetFacets,
    DatasetResponse,
    EvaluationStatusSchema,
    StudioPageExample,
    UseCaseDetailResponse,
    VersionInfo,
    VersionsResponse,
)
from app.api.training import ModelPath
from app.artifacts import artifact_version_dir, read_training_manifest
from app.core.contracts import UseCase
from app.core.exceptions import UseCaseValidationError
from app.datasets.registry import file_checksum
from app.inference.reference import format_reference, parse_reference
from app.training.jobs import EVALUATION_FILE, JobStore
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


@router.get(
    "/use-cases/{name}/datasets/{lang}/{split}",
    summary="Get one page of an annotated dataset, filtered, with facets and issues",
    responses=error_responses(404),
)
def dataset_detail(
    name: str,
    lang: str,
    split: Literal["train", "eval"],
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    q: str | None = None,
    intent: str | None = None,
    entity: str | None = None,
    role: str | None = None,
    label: str | None = None,
    issues: Literal["any", "error", "warning"] | None = None,
) -> DatasetResponse:
    """One page of a dataset file. Filters combine with AND; validation issues never fail
    the call (they are attached to examples, or reported in `file_issues`)."""
    use_case = _load_use_case(name)
    if lang not in use_case.languages:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "language not declared by the use case")
    use_cases_dir = get_settings().use_cases_dir
    path = use_cases_dir / use_case.name / lang / f"{split}.yaml"
    try:
        index = load_dataset_index(path, use_case_def_path(use_cases_dir, name), use_case)
    except DatasetNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "dataset not found") from exc
    except DatasetUnreadable as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    filters = DatasetFilters(
        q=q, intent=intent, entity=entity, role=role, label=label, issues=issues
    )
    page = query_dataset(index, filters, offset, limit)
    return DatasetResponse(
        use_case=use_case.name,
        language=lang,
        split=split,
        header=index.header,
        examples=[
            StudioPageExample(**ex.model_dump(), issues=list(ex_issues))
            for ex, ex_issues in page.examples
        ],
        total=page.total,
        total_all=page.total_all,
        offset=offset,
        limit=limit,
        facets=DatasetFacets(**page.facets),
        issue_totals=index.issue_totals,
        file_issues=list(index.file_issues),
        revision=index.revision,
    )


def version_sort_key(version: str) -> tuple[tuple[int, ...], str]:
    return tuple(int(n) for n in re.findall(r"\d+", version)), version


def _evaluation_status(raw: Any) -> EvaluationStatusSchema | None:
    """A job record's evaluation block; a malformed one degrades to None."""
    if not isinstance(raw, dict):
        return None
    try:
        return EvaluationStatusSchema(**raw)
    except (TypeError, ValueError):
        return None


@router.get(
    "/use-cases/{name}/versions",
    summary="List a use case's model versions",
    responses=error_responses(404),
)
def use_case_versions(name: str, request: Request) -> VersionsResponse:
    """Versions known from training job records and artifact folders, newest first."""
    use_case = _load_use_case(name)
    artifacts_dir = get_settings().artifacts_dir
    records = {
        str(r["version"]): r
        for r in JobStore(artifacts_dir).records(use_case.name)
        if r.get("version")
    }
    use_case_dir = artifacts_dir / use_case.name
    folders = (
        {p.name for p in use_case_dir.iterdir() if p.is_dir() and not p.name.startswith(".")}
        if use_case_dir.is_dir()
        else set()
    )
    store = getattr(request.app.state, "model_store", None)
    active = store.active_version(use_case.name) if store is not None else None
    loaded = set(store.loaded(use_case.name)) if store is not None else set()
    versions: list[VersionInfo] = []
    for version in sorted(set(records) | folders, key=version_sort_key, reverse=True):
        record = records.get(version, {})
        version_dir = artifact_version_dir(artifacts_dir, use_case.name, version)
        evaluation = _evaluation_status(record.get("evaluation"))
        versions.append(
            VersionInfo(
                model=format_reference(use_case.name, version),
                version=version,
                status=record.get("status"),
                error=record.get("error"),
                submitted_at=record.get("submitted_at"),
                started_at=record.get("started_at"),
                finished_at=record.get("finished_at"),
                evaluation=evaluation,
                has_artifacts=version in folders,
                has_training_record=(version_dir / "training.json").is_file(),
                has_evaluation=(version_dir / EVALUATION_FILE).is_file(),
                active=None if store is None else version == active,
                loaded=None if store is None else version in loaded,
            )
        )
    return VersionsResponse(use_case=use_case.name, versions=versions)


@router.get(
    "/models/{model}/training",
    summary="Get a version's training record",
    responses=error_responses(404),
)
def training_record(model: ModelPath) -> dict[str, Any]:
    """The `training.json` manifest of an explicit `<use_case>:<version>`."""
    use_case, version = parse_reference(model)
    record = None
    if version:
        record = read_training_manifest(
            artifact_version_dir(get_settings().artifacts_dir, use_case, version)
        )
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "training record not found")
    return record
