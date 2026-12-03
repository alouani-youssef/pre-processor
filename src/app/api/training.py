"""Use-case catalog, asynchronous training and training status endpoints.

Design: docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md
"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Path, Request, status

from app.inference.reference import (
    LATEST,
    REFERENCE_PATTERN,
    format_reference,
    parse_reference,
)
from app.inference.store import ModelStore, refresh_use_case
from app.training.jobs import TrainingJobs
from app.training.service import TrainingError
from app.use_cases.catalog import dataset_availability, discover_use_cases, load_registered_use_case
from settings import Settings, get_settings

from .docs import error_responses
from .schemas import (
    TrainingAcceptedResponse,
    TrainingRequest,
    TrainingStatusResponse,
    UseCaseInfo,
    UseCasesResponse,
)

router = APIRouter(prefix="/v1", tags=["training"])

ModelPath = Annotated[
    str,
    Path(
        max_length=201,
        pattern=REFERENCE_PATTERN,
        description="`<use_case>:<version>` as returned by `POST /v1/training`",
    ),
]


def refresh_served_models(app: FastAPI, settings: Settings, use_case_name: str) -> None:
    """Rescan one use case so new versions are served without a restart."""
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


def get_training_jobs(request: Request) -> TrainingJobs:
    jobs: TrainingJobs | None = getattr(request.app.state, "training_jobs", None)
    if jobs is None:
        settings = get_settings()
        app = request.app
        jobs = TrainingJobs(
            settings, on_trained=lambda uc: refresh_served_models(app, settings, uc)
        )
        app.state.training_jobs = jobs
    return jobs


Jobs = Annotated[TrainingJobs, Depends(get_training_jobs)]


@router.get("/use-cases", summary="List use cases")
def list_use_cases(request: Request) -> UseCasesResponse:
    """Registered use cases, their datasets, which languages can be trained, and their models."""
    settings = get_settings()
    store: ModelStore | None = getattr(request.app.state, "model_store", None)
    found, errors = discover_use_cases(settings.use_cases_dir)
    entries: list[UseCaseInfo] = []
    for name, use_case in found.items():
        datasets = dataset_availability(settings.use_cases_dir, use_case)
        versions = store.versions(name) if store is not None else []
        entries.append(
            UseCaseInfo(
                name=name,
                valid=True,
                ontology_version=use_case.version,
                languages=list(use_case.languages),
                datasets=datasets,
                # Document use cases are not trainable here yet (message trainer only).
                trainable_languages=[]
                if use_case.is_document
                else [lang for lang, splits in datasets.items() if all(splits.values())],
                models=[format_reference(name, v) for v in sorted(versions, reverse=True)],
            )
        )
    entries.extend(UseCaseInfo(name=name, valid=False, error=err.kind, error_message=err.message)
        for name, err in errors.items())
    return UseCasesResponse(use_cases=sorted(entries, key=lambda e: e.name))


@router.post(
    "/training",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Queue training",
    responses=error_responses(404, 409),
)
def train(body: TrainingRequest, jobs: Jobs) -> TrainingAcceptedResponse:
    """Queue training and return the model reference at once; poll `status_url` for progress.

    Unchanged training inputs reuse the existing version or running job (`reused: true`).
    """
    try:
        submission = jobs.submit(body.use_case, body.version, body.language)
    except TrainingError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    record = submission.record
    return TrainingAcceptedResponse(
        accepted=True,
        model=record["model"],
        status=record["status"],
        reused=submission.reused,
        status_url=f"/v1/training/{record['model']}",
    )


@router.get(
    "/training/{model}", summary="Get a training job's status", responses=error_responses(404)
)
def training_status(model: ModelPath, jobs: Jobs) -> TrainingStatusResponse:
    """Status of the training job (or trained version) for `<use_case>:<version>`."""
    use_case, version = parse_reference(model)
    if version is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"a version is required (`{use_case}:<version>`); `{LATEST}` is not a job",
        )
    record = jobs.status(use_case, version)
    if record is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown training job: {model}")
    return TrainingStatusResponse.model_validate(record)
