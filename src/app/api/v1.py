"""`/v1` endpoints: layer 0 (detect, normalize, tokenize, process, languages), models,
model metrics, evaluation and parse.

Design: docs/superpowers/specs/2026-11-30-api-endpoints-design.md

`unsupported` and `uncertain` languages are answers (200), not errors; tokens are only
produced for a detected language. A model that failed to load at startup gives 503.
Routes are sync so FastText and spaCy run in the thread pool, off the event loop.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.artifacts import artifact_version_dir, latest_artifact_version, read_model_metrics
from app.core.contracts import SUPPORTED_LANGUAGES
from app.core.exceptions import UseCaseValidationError
from app.core.interfaces import LanguageDetector, LanguageProcessor
from app.inference.document import UnknownInputFieldError
from app.inference.reference import REFERENCE_PATTERN, format_reference, parse_reference
from app.inference.store import (
    ModelStore,
    ModelUnavailableError,
    UnknownModelVersionError,
    UnknownUseCaseError,
)
from app.language.capabilities import LANGUAGE_CAPABILITIES, Capability
from app.language.processing import normalize
from app.use_cases.catalog import (
    UseCaseNameMismatchError,
    UseCaseNotFoundError,
    load_registered_use_case,
)
from settings import get_settings

from .docs import error_responses
from .schemas import (
    DetectResponse,
    LanguageInfo,
    LanguagesResponse,
    ModelInfo,
    ModelMetricsResponse,
    ModelsResponse,
    NormalizeResponse,
    ParseRequest,
    ParseResponse,
    ProcessResponse,
    TextRequest,
    TokenizeResponse,
    TokenResponse,
    TrainingStatusResponse,
)
from .training import Jobs

router = APIRouter(prefix="/v1")

_CAPABILITY_ORDER: tuple[Capability, ...] = ("detection", "normalization", "tokenization")


def get_detector(request: Request) -> LanguageDetector:
    detector: LanguageDetector | None = getattr(request.app.state, "language_detector", None)
    if detector is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "language model unavailable")
    return detector


def get_processor(request: Request) -> LanguageProcessor:
    processor: LanguageProcessor | None = getattr(request.app.state, "text_processor", None)
    if processor is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "tokenizer unavailable")
    return processor


Detector = Annotated[LanguageDetector, Depends(get_detector)]
Processor = Annotated[LanguageProcessor, Depends(get_processor)]


def get_model_store(request: Request) -> ModelStore:
    store: ModelStore | None = getattr(request.app.state, "model_store", None)
    if store is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "inference model unavailable")
    return store


def get_optional_model_store(request: Request) -> ModelStore | None:
    return getattr(request.app.state, "model_store", None)


Store = Annotated[ModelStore, Depends(get_model_store)]
OptionalStore = Annotated[ModelStore | None, Depends(get_optional_model_store)]
# `<model_name>[:<model_version>]`; the model name is the use case name.
ModelQuery = Annotated[
    str,
    Query(
        max_length=201,
        pattern=REFERENCE_PATTERN,
        description="`<use_case>[:<version>]`; a bare name means `<use_case>:latest`, "
        "the active version",
        examples=["reservation_management:latest", "reservation_management:v1.0.0"],
    ),
]


@router.post(
    "/detect",
    tags=["language"],
    summary="Detect the language",
    responses=error_responses(503),
)
def detect(body: TextRequest, detector: Detector) -> DetectResponse:
    """Identify the message language. Never guesses: `unsupported` or `uncertain` instead."""
    return DetectResponse.from_detection(detector.detect(body.text))


@router.post("/normalize", tags=["language"], summary="Normalize text")
def normalize_text(body: TextRequest) -> NormalizeResponse:
    """Normalize the text, with a per-character map back to the original. Language-independent."""
    return NormalizeResponse.from_normalized(normalize(body.text))


@router.post(
    "/tokenize",
    tags=["language"],
    summary="Detect the language and tokenize",
    responses=error_responses(503),
)
def tokenize(body: TextRequest, detector: Detector, processor: Processor) -> TokenizeResponse:
    """Detect the language, then tokenize in original offsets if it was detected."""
    detection = detector.detect(body.text)
    tokens = None
    if detection.language is not None:
        processed = processor.process(body.text, detection.language)
        tokens = [TokenResponse.from_token(t) for t in processed.tokens]
    return TokenizeResponse(detection=DetectResponse.from_detection(detection), tokens=tokens)


@router.post(
    "/process",
    tags=["language"],
    summary="Run layer 0",
    responses=error_responses(503),
)
def process(body: TextRequest, detector: Detector, processor: Processor) -> ProcessResponse:
    """Run layer 0: detection, normalization, and tokenization for a detected language."""
    detection = detector.detect(body.text)
    if detection.language is None:
        normalized, tokens = normalize(body.text), None
    else:
        processed = processor.process(body.text, detection.language)
        normalized = processed.normalized
        tokens = [TokenResponse.from_token(t) for t in processed.tokens]
    return ProcessResponse(
        detection=DetectResponse.from_detection(detection),
        normalized=NormalizeResponse.from_normalized(normalized),
        tokens=tokens,
    )


@router.get("/languages", tags=["language"], summary="List supported languages")
def languages() -> LanguagesResponse:
    """Supported languages and what layer 0 can do for each."""
    return LanguagesResponse(
        languages=[
            LanguageInfo(
                code=code,
                capabilities=[c for c in _CAPABILITY_ORDER if c in LANGUAGE_CAPABILITIES[code]],
            )
            for code in SUPPORTED_LANGUAGES
        ]
    )


@router.get(
    "/models",
    tags=["models"],
    summary="List servable models",
    responses=error_responses(503),
)
def models(store: Store) -> ModelsResponse:
    """Every servable model as `<use_case>:<version>`; per use case the active one first."""
    entries: list[ModelInfo] = []
    for name in store.use_cases():
        active = store.active_version(name)
        loaded = set(store.loaded(name))
        newest_first = sorted(store.versions(name), reverse=True)
        ordered = sorted(newest_first, key=lambda v: v != active)  # stable: active first
        entries.extend(
            ModelInfo(
                model=format_reference(name, version),
                use_case=name,
                version=version,
                active=version == active,
                loaded=version in loaded,
            )
            for version in ordered
        )
    return ModelsResponse(models=entries)


@router.get(
    "/metrics",
    tags=["models"],
    summary="Get a model's metrics",
    responses=error_responses(404, 503),
)
def model_metrics(store: OptionalStore, model: ModelQuery) -> ModelMetricsResponse:
    """Evaluation report and training metrics of `?model=<use_case>[:<version>]`.

    A bare name or the `latest` tag selects the use case's active version; the response's
    `model` is the resolved reference. An explicit version not served by the store (or with
    no store running) is read from its artifact folder.
    """
    use_case, version = parse_reference(model)
    if version:
        ref = store.ref(use_case, version) if store is not None else None
        path = (
            ref.path
            if ref is not None
            else artifact_version_dir(get_settings().artifacts_dir, use_case, version)
        )
        if ref is not None or path.is_dir():
            return ModelMetricsResponse(
                model=format_reference(use_case, version), **read_model_metrics(path)
            )
    if store is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "inference model unavailable")
    if use_case not in store.use_cases():
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown use case: {use_case}")
    version = version or store.active_version(use_case)
    ref = store.ref(use_case, version) if version else None
    if ref is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown model: {model}")
    return ModelMetricsResponse(
        model=format_reference(use_case, ref.version), **read_model_metrics(ref.path)
    )


@router.post(
    "/evaluate",
    tags=["evaluation"],
    summary="Evaluate a model version",
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(404),
)
def evaluate(request: Request, model: ModelQuery, jobs: Jobs) -> TrainingStatusResponse:
    """Queue the end-to-end evaluation of `?model=<use_case>[:<version>]` (with threshold
    calibration) on its language-specific eval datasets.

    Answers 202 with the version's job record; follow `evaluation.status` on
    `GET /v1/training/{model}`. The report is saved and served by `GET /v1/metrics`. An
    evaluation already queued or running is not queued twice. A bare name or the `latest`
    tag selects the use case's active version.
    """
    use_case_name, version = parse_reference(model)
    settings = get_settings()
    try:
        use_case = load_registered_use_case(settings.use_cases_dir, use_case_name)
    except UseCaseNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "registered use case not found") from exc
    except (UseCaseValidationError, UseCaseNameMismatchError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    use_case_dir = settings.use_cases_dir / use_case_name

    eval_paths = {lang: use_case_dir / lang / "eval.yaml" for lang in use_case.languages}
    if not any(path.is_file() for path in eval_paths.values()):
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"evaluation dataset not found: {', '.join(str(p) for p in eval_paths.values())}",
        )

    if version is None:  # `latest`: the version /v1/parse serves, else the newest on disk
        store: ModelStore | None = getattr(request.app.state, "model_store", None)
        version = (
            (store.active_version(use_case.name) if store is not None else None)
            or settings.model_versions.get(use_case.name)
            or latest_artifact_version(
                settings.artifacts_dir, use_case.name, list(use_case.languages)
            )
        )
    if version is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"no trained model for use case: {use_case_name}"
        )

    record = jobs.schedule_evaluation(use_case.name, version, use_case)
    if record is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"unknown model: {format_reference(use_case_name, version)} (not trained)",
        )
    return TrainingStatusResponse.model_validate(record)


@router.post(
    "/parse",
    tags=["inference"],
    summary="Parse a message",
    responses=error_responses(404, 503),
)
def parse(
    body: ParseRequest,
    request: Request,
    store: Store,
    model: ModelQuery,
) -> ParseResponse:
    """Run the full NLU pipeline: `?model=<use_case>[:<version>]`.

    A bare name or the `latest` tag selects the use case's active version.
    """
    use_case, model_version = parse_reference(model)
    try:
        engine = store.get(use_case, model_version)
    except (UnknownUseCaseError, UnknownModelVersionError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, exc.args[0]) from exc
    except ModelUnavailableError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except Exception as exc:  # a version that fails to load from disk
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, f"model failed to load: {type(exc).__name__}"
        ) from exc

    detector: LanguageDetector | None = getattr(request.app.state, "language_detector", None)
    if detector is None:  # the language is always detected
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "language model unavailable")

    try:
        response = engine.parse(body.to_contract(), detector=detector)
    except UnknownInputFieldError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return ParseResponse.from_inference(response)
