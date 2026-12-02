"""`/v1` layer-0 endpoints: detect, normalize, tokenize, process, languages.

Design: docs/superpowers/specs/2026-11-30-api-endpoints-design.md

`unsupported` and `uncertain` languages are answers (200), not errors; tokens are only
produced for a detected language. A model that failed to load at startup gives 503.
Routes are sync so FastText and spaCy run in the thread pool, off the event loop.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
import httpx

from app.artifacts import latest_artifact_version
from app.core.contracts import SUPPORTED_LANGUAGES
from app.core.exceptions import UseCaseValidationError
from app.core.interfaces import LanguageDetector, LanguageProcessor
from app.evaluation.end_to_end import evaluate_all
from app.inference.engine import default_extractor
from app.inference.store import ModelStore, UnknownModelVersionError
from app.language.capabilities import LANGUAGE_CAPABILITIES, Capability
from app.language.processing import normalize
from app.training.service import TrainingError, run_training
from app.use_cases.loader import load_use_case
from settings import get_settings

from .schemas import (
    DetectResponse,
    EvaluationRequest,
    LanguageInfo,
    LanguagesResponse,
    ModelsResponse,
    NormalizeResponse,
    ParseRequest,
    ParseResponse,
    ProcessResponse,
    TextRequest,
    TokenizeResponse,
    TokenResponse,
    TrainingRequest,
    TrainingResponse,
)

router = APIRouter(prefix="/v1", tags=["language"])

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
    if store is None or not store.versions():
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "inference model unavailable")
    return store


Store = Annotated[ModelStore, Depends(get_model_store)]


@router.post("/detect")
def detect(body: TextRequest, detector: Detector) -> DetectResponse:
    """Identify the message language. Never guesses: `unsupported` or `uncertain` instead."""
    return DetectResponse.from_detection(detector.detect(body.text))


@router.post("/normalize")
def normalize_text(body: TextRequest) -> NormalizeResponse:
    """Normalize the text, with a per-character map back to the original. Language-independent."""
    return NormalizeResponse.from_normalized(normalize(body.text))


@router.post("/tokenize")
def tokenize(body: TextRequest, detector: Detector, processor: Processor) -> TokenizeResponse:
    """Detect the language, then tokenize in original offsets if it was detected."""
    detection = detector.detect(body.text)
    tokens = None
    if detection.language is not None:
        processed = processor.process(body.text, detection.language)
        tokens = [TokenResponse.from_token(t) for t in processed.tokens]
    return TokenizeResponse(detection=DetectResponse.from_detection(detection), tokens=tokens)


@router.post("/process")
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


@router.get("/languages")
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


@router.get("/models")
def models(store: Store) -> ModelsResponse:
    """List loaded model versions and the active default version."""
    return ModelsResponse(active_version=store.active_version, versions=store.versions())


@router.post("/training", response_model=TrainingResponse)
def training(body: TrainingRequest) -> TrainingResponse:
    """Train both model families, reusing the version when train inputs are unchanged."""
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


@router.post("/evaluate")
def evaluate(body: EvaluationRequest) -> dict[str, Any]:
    """Evaluate a registered use case against its language-specific eval datasets."""
    settings = get_settings()
    registry_root = settings.use_cases_dir.resolve()
    use_case_dir = settings.use_cases_dir / body.use_case
    resolved_dir = use_case_dir.resolve()
    if (
        not use_case_dir.is_dir()
        or use_case_dir.parent.resolve() != registry_root
        or not resolved_dir.is_relative_to(registry_root)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "registered use case not found")

    ontology_path = use_case_dir / "def.yaml"
    if not ontology_path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "use case ontology not found")
    try:
        use_case = load_use_case(ontology_path)
    except UseCaseValidationError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc

    eval_paths = {lang: use_case_dir / lang / "eval.yaml" for lang in use_case.languages}
    missing_datasets = [str(path) for path in eval_paths.values() if not path.is_file()]
    if missing_datasets:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            f"evaluation dataset not found: {', '.join(missing_datasets)}",
        )

    try:
        version = body.version or settings.model_version or latest_artifact_version(
            settings.artifacts_dir, use_case.name, list(use_case.languages)
        )
        if version is None:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                "no complete versioned artifacts found for this use case",
            )
        with httpx.Client(timeout=settings.duckling_timeout_seconds) as client:
            extract_fn = default_extractor(use_case, client, settings.duckling_url)
            return evaluate_all(
                use_case=use_case,
                artifacts_dir=settings.artifacts_dir,
                version=version,
                eval_paths=eval_paths,
                extract_fn=extract_fn,
                calibrate=body.calibrate,
            )
    except FileNotFoundError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"evaluation artifact not found: {exc.filename or exc}"
        ) from exc


@router.post("/parse")
def parse(
    body: ParseRequest,
    request: Request,
    store: Store,
    model_version: str | None = None,
) -> ParseResponse:
    """Run the full 6-layer NLU pipeline using the active or requested model version."""
    target_version = body.model_version or model_version
    try:
        engine = store.get(target_version)
    except UnknownModelVersionError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    if engine is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "inference model unavailable")

    detector: LanguageDetector | None = getattr(request.app.state, "language_detector", None)
    if body.language is None and detector is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "language model unavailable")

    return ParseResponse.from_inference(engine.parse(body.to_contract(), detector=detector))
