"""Read-only Studio endpoints: use-case ontology and datasets."""

import re
from typing import Any, Literal

import yaml
from fastapi import APIRouter, HTTPException, Request, status

from app.api.docs import error_responses
from app.api.schemas import (
    DatasetResponse,
    EvaluationStatusSchema,
    StudioExample,
    StudioIssue,
    StudioLabel,
    StudioSpan,
    UseCaseDetailResponse,
    VersionInfo,
    VersionsResponse,
)
from app.api.training import ModelPath
from app.artifacts import artifact_version_dir, read_training_manifest
from app.core.contracts import UseCase
from app.core.exceptions import UseCaseValidationError
from app.datasets.registry import file_checksum
from app.datasets.validation import dataset_header, examples_of, validate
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


def _str(value: Any) -> str:
    """`str(value)`, with YAML null as the empty string."""
    return "" if value is None else str(value)


def _is_offset(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _to_example(raw: dict[str, Any]) -> StudioExample | None:
    """Map a raw example; malformed ones (no `text` / `intent`) are skipped, `validate`
    reports them."""
    if "text" not in raw or "intent" not in raw:
        return None
    text = _str(raw["text"])
    spans: list[StudioSpan] = []
    labels: list[StudioLabel] = []
    annotations = raw.get("entities")
    for a in annotations if isinstance(annotations, list) else []:
        if not isinstance(a, dict):
            continue
        type_, value = _str(a.get("type")), _str(a.get("value"))
        if "start" in a and "end" in a:
            start, end = a["start"], a["end"]
            valid = (
                _is_offset(start)
                and _is_offset(end)
                and (0 <= start < end <= len(text) and text[start:end] == value)
            )
            role = a.get("role")
            spans.append(
                StudioSpan(
                    type=type_,
                    value=value,
                    start=start if _is_offset(start) else 0,
                    end=end if _is_offset(end) else 0,
                    normalized=a.get("normalized"),
                    role=None if role is None else str(role),
                    invalid=not valid,
                )
            )
        else:
            labels.append(StudioLabel(type=type_, value=value, normalized=a.get("normalized")))
    return StudioExample(
        id=_str(raw.get("id")),
        text=text,
        intent=_str(raw["intent"]),
        spans=spans,
        labels=labels,
    )


@router.get(
    "/use-cases/{name}/datasets/{lang}/{split}",
    summary="Get an annotated dataset with its validation issues",
    responses=error_responses(404),
)
def dataset_detail(name: str, lang: str, split: Literal["train", "eval"]) -> DatasetResponse:
    """The examples of one dataset file, plus every validation issue found in it."""
    use_case = _load_use_case(name)
    if lang not in use_case.languages:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "language not declared by the use case")
    path = get_settings().use_cases_dir / use_case.name / lang / f"{split}.yaml"
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "dataset not found") from exc
    except UnicodeDecodeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "dataset is not UTF-8") from exc
    except yaml.YAMLError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "invalid dataset YAML") from exc
    header = dataset_header(raw)
    if header is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "the file must contain a `dataset:` mapping"
        )
    examples = [e for e in map(_to_example, examples_of(raw)) if e is not None]
    return DatasetResponse(
        use_case=use_case.name,
        language=lang,
        split=split,
        header={k: v for k, v in header.items() if k != "examples"},
        examples=examples,
        issues=[StudioIssue(**vars(i)) for i in validate(raw, use_case)],
        revision=file_checksum(path),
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
