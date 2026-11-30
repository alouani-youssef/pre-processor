"""Builds the layer-0 components from settings at startup.

A model that fails to load never blocks startup: the component is `None`, the failure is
logged, and `/ready` reports it. The status detail is the error class only, never a path.
"""

import logging
from dataclasses import dataclass, field

from settings import Settings

from .core.contracts import SUPPORTED_LANGUAGES
from .core.interfaces import LanguageDetector, LanguageProcessor
from .language.detection import FastTextDetector
from .language.processing import SpacyTokenizer, TextProcessor
from .readiness import DependencyStatus

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LanguageServices:
    detector: LanguageDetector | None
    processor: LanguageProcessor | None
    statuses: dict[str, DependencyStatus] = field(default_factory=dict)


def _load_detector(settings: Settings) -> tuple[LanguageDetector | None, DependencyStatus]:
    try:
        detector = FastTextDetector(
            settings.fasttext_model_path,
            supported=SUPPORTED_LANGUAGES,
            threshold=settings.language_threshold,
            floor=settings.language_floor,
        )
    except (OSError, ValueError) as exc:
        logger.error("FastText model failed to load: %s", exc)
        return None, DependencyStatus(ok=False, detail=type(exc).__name__)
    return detector, DependencyStatus(ok=True)


def _load_processor(settings: Settings) -> tuple[LanguageProcessor | None, DependencyStatus]:
    missing = [lang for lang in SUPPORTED_LANGUAGES if lang not in settings.spacy_models]
    if missing:
        logger.error("No spaCy model configured for: %s", ", ".join(missing))
        return None, DependencyStatus(ok=False, detail=f"no model for: {', '.join(missing)}")
    tokenizer = SpacyTokenizer(settings.spacy_models)
    try:
        for language in settings.spacy_models:
            tokenizer.loaded(language)  # eager: a missing model shows at startup, not mid-request
    except (OSError, ValueError) as exc:
        logger.error("spaCy model failed to load: %s", exc)
        return None, DependencyStatus(ok=False, detail=type(exc).__name__)
    return TextProcessor(tokenizer), DependencyStatus(ok=True)


def load_language_services(settings: Settings) -> LanguageServices:
    detector, detector_status = _load_detector(settings)
    processor, processor_status = _load_processor(settings)
    return LanguageServices(
        detector=detector,
        processor=processor,
        statuses={"fasttext_model": detector_status, "spacy_models": processor_status},
    )
