"""Full 6-layer NLU inference engine (spec §2.3 & §8)."""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.classification.intent import IntentClassifier
from app.classification.model import TextClassifier
from app.classification.rating import explicit_rating
from app.core.contracts import (
    DetectedLanguage,
    Entity,
    InferenceRequest,
    InferenceResponse,
    LanguageCode,
    MessageLabel,
    ProcessingContext,
    ResponseMetadata,
    UseCase,
)
from app.core.interfaces import EntityExtractor, LanguageDetector
from app.extraction.aggregation import resolve as resolve_entities
from app.extraction.candidates import extract_candidates
from app.extraction.constraints import check as check_constraints
from app.extraction.dictionary import StatusDictionary
from app.extraction.duckling import DucklingExtractor
from app.extraction.patterns import (
    EmailExtractor,
    PhoneExtractor,
    RatingExtractor,
    ReferenceExtractor,
)
from app.packaging import verify_package
from app.slots.resolution import resolve_slots
from app.slots.tagger import SlotTagger
from app.slots.training import allowed_labels

ExtractFn = Callable[[str, ProcessingContext], list[Entity]]


def default_extractor(
    use_case: UseCase, client: httpx.Client, duckling_url: str
) -> ExtractFn:
    """Build the standard layer 1–2 entity extraction pipeline for a use case."""
    status = next((d for d in use_case.entities if d.type == "status"), None)
    first: list[EntityExtractor] = [
        ReferenceExtractor(),
        EmailExtractor(),
        PhoneExtractor(),
        RatingExtractor(),
    ]
    if status is not None:
        first.append(StatusDictionary(status.aliases or {}, status.allowed_values or []))
    then: list[EntityExtractor] = [DucklingExtractor(client, duckling_url)]

    def extract(text: str, ctx: ProcessingContext) -> list[Entity]:
        found = resolve_entities(extract_candidates(text, ctx, first, then)).entities
        return check_constraints(found, use_case.entities, ctx)

    return extract


@dataclass
class LanguageModels:
    intent_classifier: IntentClassifier
    policy_classifier: TextClassifier | None
    rating_classifier: TextClassifier | None
    slot_tagger: SlotTagger


def _apply_calibrated_thresholds(use_case: UseCase, metadata: dict[str, Any]) -> UseCase:
    th = metadata.get("thresholds")
    if not isinstance(th, dict):
        return use_case
    updated = use_case.thresholds.model_copy(
        update={
            key: float(th[key])
            for key in ("language", "intent", "slot")
            if key in th and th[key] is not None
        }
    )
    return use_case.model_copy(update={"thresholds": updated})


def _load_optional_classifier(path: Path) -> TextClassifier | None:
    return TextClassifier.load(path) if path.is_file() else None


class InferenceEngine:
    """Executes layers 0–5 for a loaded model version."""

    def __init__(
        self,
        *,
        version: str,
        use_case: UseCase,
        models: dict[LanguageCode, LanguageModels],
        extract_fn: ExtractFn,
        detector: LanguageDetector | None = None,
    ) -> None:
        self.version = version
        self.use_case = use_case
        self.models = models
        self._extract_fn = extract_fn
        self._detector = detector

    @classmethod
    def from_package(
        cls,
        package_dir: Path,
        *,
        extract_fn: ExtractFn | None = None,
        client: httpx.Client | None = None,
        duckling_url: str | None = None,
        detector: LanguageDetector | None = None,
        verify: bool = True,
    ) -> "InferenceEngine":
        manifest = verify_package(package_dir) if verify else None
        ontology_data = json.loads((package_dir / "ontology.json").read_text(encoding="utf-8"))
        use_case = UseCase.model_validate(ontology_data)

        meta_path = package_dir / "metadata.json"
        metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
        use_case = _apply_calibrated_thresholds(use_case, metadata)

        version = manifest.version if manifest is not None else str(metadata.get("version", "unknown"))
        models: dict[LanguageCode, LanguageModels] = {}
        for lang in use_case.languages:
            cls_dir = package_dir / "intent-model" / lang
            slot_dir = package_dir / "slot-model" / lang / "model"
            models[lang] = LanguageModels(
                intent_classifier=IntentClassifier(
                    TextClassifier.load(cls_dir / "intent.joblib"),
                    threshold=use_case.thresholds.intent,
                ),
                policy_classifier=_load_optional_classifier(cls_dir / "policy_topic.joblib"),
                rating_classifier=_load_optional_classifier(cls_dir / "feedback_rating.joblib"),
                slot_tagger=SlotTagger.load(slot_dir),
            )

        if extract_fn is None:
            if client is None or duckling_url is None:
                raise ValueError("either extract_fn or (client, duckling_url) must be provided")
            extract_fn = default_extractor(use_case, client, duckling_url)

        return cls(
            version=version,
            use_case=use_case,
            models=models,
            extract_fn=extract_fn,
            detector=detector,
        )

    @classmethod
    def from_artifacts(
        cls,
        use_case: UseCase,
        artifacts_dir: Path,
        *,
        version: str = "dev",
        extract_fn: ExtractFn | None = None,
        client: httpx.Client | None = None,
        duckling_url: str | None = None,
        detector: LanguageDetector | None = None,
    ) -> "InferenceEngine":
        models: dict[LanguageCode, LanguageModels] = {}
        for lang in use_case.languages:
            cls_dir = artifacts_dir / "classifiers" / lang
            slot_dir = artifacts_dir / "slots" / lang / "model"
            models[lang] = LanguageModels(
                intent_classifier=IntentClassifier(
                    TextClassifier.load(cls_dir / "intent.joblib"),
                    threshold=use_case.thresholds.intent,
                ),
                policy_classifier=_load_optional_classifier(cls_dir / "policy_topic.joblib"),
                rating_classifier=_load_optional_classifier(cls_dir / "feedback_rating.joblib"),
                slot_tagger=SlotTagger.load(slot_dir),
            )
        if extract_fn is None:
            if client is None or duckling_url is None:
                raise ValueError("either extract_fn or (client, duckling_url) must be provided")
            extract_fn = default_extractor(use_case, client, duckling_url)

        return cls(
            version=version,
            use_case=use_case,
            models=models,
            extract_fn=extract_fn,
            detector=detector,
        )

    def _elapsed_ms(self, started: float) -> float:
        return round((time.perf_counter() - started) * 1000.0, 2)

    def _empty_response(
        self, request: InferenceRequest, language: DetectedLanguage, started: float
    ) -> InferenceResponse:
        return InferenceResponse(
            text=request.text,
            language=language,
            intent=None,
            intents=[],
            entities=[],
            slots={},
            labels=[],
            missing_slots=[],
            metadata=ResponseMetadata(
                model_version=self.version,
                processing_time_ms=self._elapsed_ms(started),
            ),
        )

    def parse(
        self, request: InferenceRequest, *, detector: LanguageDetector | None = None
    ) -> InferenceResponse:
        started = time.perf_counter()

        # Layer 0: language identification
        lang: LanguageCode | None = request.language
        if lang is not None:
            detected_lang = DetectedLanguage(code=lang, confidence=1.0)
        else:
            det_service = detector or self._detector
            if det_service is None:
                raise RuntimeError("language detector unavailable")
            det = det_service.detect(request.text)
            if det.language is None:
                return self._empty_response(
                    request,
                    DetectedLanguage(code=det.status, confidence=det.confidence),
                    started,
                )
            lang = det.language
            detected_lang = DetectedLanguage(code=lang, confidence=det.confidence)

        if lang not in self.models:
            return self._empty_response(request, detected_lang, started)

        lang_models = self.models[lang]
        locale = "en_US" if lang == "en" else "fr_FR"
        ctx = ProcessingContext(
            language=lang,
            reference_time=request.reference_time,
            timezone=request.timezone,
            locale=locale,
        )

        # Layers 1–2: entity extraction & constraint checks
        entities = self._extract_fn(request.text, ctx)

        # Layer 3: intent & label classification
        intent_pred = lang_models.intent_classifier.predict(request.text, ctx)
        labels: list[MessageLabel] = []
        if intent_pred.intent is not None:
            if (
                intent_pred.intent.name == "policy.inquiry"
                and lang_models.policy_classifier is not None
            ):
                top_policy, top_prob = lang_models.policy_classifier.predict_proba(request.text)[0]
                labels.append(
                    MessageLabel(
                        name="policy_topic",
                        value=top_policy,
                        confidence=min(top_prob, 1.0),
                    )
                )
            elif intent_pred.intent.name == "feedback.submit":
                explicit = explicit_rating(request.text, lang)
                if explicit is not None:
                    labels.append(
                        MessageLabel(name="feedback_rating", value=explicit, confidence=1.0)
                    )
                elif lang_models.rating_classifier is not None:
                    top_rating, top_prob = lang_models.rating_classifier.predict_proba(
                        request.text
                    )[0]
                    labels.append(
                        MessageLabel(
                            name="feedback_rating",
                            value=top_rating,
                            confidence=min(top_prob, 1.0),
                        )
                    )

        # Layers 4–5: slot tagging & resolution
        slots = {}
        missing_slots: list[str] = []
        if intent_pred.intent is not None:
            allowed = allowed_labels(self.use_case, intent_pred.intent.name)
            spans = (
                lang_models.slot_tagger.tag(request.text, entities, allowed)
                if allowed
                else []
            )
            resolved = resolve_slots(
                intent_pred.intent.name, spans, entities, self.use_case, ctx
            )
            slots = resolved.slots
            missing_slots = resolved.missing
            labels.extend(resolved.labels)

        return InferenceResponse(
            text=request.text,
            language=detected_lang,
            intent=intent_pred.intent,
            intents=intent_pred.candidates if request.options.include_intents else [],
            entities=entities if request.options.include_entities else [],
            slots=slots if request.options.include_slots else {},
            labels=labels,
            missing_slots=missing_slots if request.options.include_slots else [],
            metadata=ResponseMetadata(
                model_version=self.version,
                processing_time_ms=self._elapsed_ms(started),
            ),
        )
