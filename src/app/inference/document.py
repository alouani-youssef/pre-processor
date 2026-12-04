"""Inference for document use cases (design: 2026-12-04-document-trainer-design.md, step 1).

Language → intent (fixed when the version was trained on one intent) → calibrated document
labels → slots. Label slots take the label's value; a label below its threshold falls back
to its `unstated` value, or leaves the slot empty. Entity slots stay empty until span
extraction is trained (step 2).
"""

import json
import threading
import time
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from app.artifacts import artifact_version_dir
from app.classification.encoder import Encoder, SentenceEncoder
from app.core.contracts import (
    DetectedLanguage,
    InferenceRequest,
    InferenceResponse,
    IntentCandidate,
    LanguageCode,
    MessageLabel,
    ResponseMetadata,
    SlotStatus,
    SlotValue,
    UseCase,
)
from app.core.contracts.use_case import TEXT_FIELD
from app.core.interfaces import LanguageDetector
from app.documents.labels import (
    DocumentLabelModel,
    Prediction,
    applies,
    document_encoder,
    label_input_text,
)

ENTITY_NOT_TRAINED = "entity extraction is not trained for document use cases yet"
BELOW_THRESHOLD = "below the precision threshold"


class UnknownInputFieldError(ValueError):
    """A request field the use case does not declare in `input_fields`."""


class _RecentEncoder:
    """Thread-safe LRU of the last embeddings, so the labels of one request embed the same
    document once."""

    def __init__(self, encoder: Encoder, size: int = 16) -> None:
        self.encoder = encoder
        self.name = encoder.name
        self.size = size
        self._cache: OrderedDict[str, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        with self._lock:
            missing = [t for t in dict.fromkeys(texts) if t not in self._cache]
        fresh = dict(zip(missing, self.encoder.encode(missing), strict=True)) if missing else {}
        with self._lock:
            out = []
            for t in texts:
                vector = fresh.get(t)
                if vector is None:
                    vector = self._cache[t]
                    self._cache.move_to_end(t)
                out.append(vector)
            for t, vector in fresh.items():
                self._cache[t] = vector
            while len(self._cache) > self.size:
                self._cache.popitem(last=False)
        return np.stack(out)


class _LanguageModels:
    def __init__(
        self,
        fixed_intent: str | None,
        intent: DocumentLabelModel | None,
        labels: dict[str, DocumentLabelModel],
    ) -> None:
        self.fixed_intent = fixed_intent
        self.intent = intent
        self.labels = labels


class DocumentEngine:
    def __init__(
        self,
        *,
        version: str,
        use_case: UseCase,
        models: dict[LanguageCode, _LanguageModels],
        detector: LanguageDetector | None = None,
    ) -> None:
        self.version = version
        self.use_case = use_case
        self.models = models
        self._detector = detector

    @classmethod
    def from_artifacts(
        cls,
        use_case: UseCase,
        artifacts_dir: Path,
        *,
        version: str,
        languages: Sequence[LanguageCode],
        encoders: dict[str, Path],
        detector: LanguageDetector | None = None,
    ) -> "DocumentEngine":
        version_dir = artifact_version_dir(artifacts_dir, use_case.name, version)
        models: dict[LanguageCode, _LanguageModels] = {}
        for lang in languages:
            cls_dir = version_dir / "classifiers" / lang
            metrics = json.loads((cls_dir / "metrics.json").read_text(encoding="utf-8"))
            encoder = _RecentEncoder(document_encoder(SentenceEncoder(encoders[lang])))
            labels = {
                lb.name: DocumentLabelModel.load(path, encoder)
                for lb in use_case.labels
                if (path := cls_dir / "labels" / f"{lb.name}.joblib").is_file()
            }
            intent_path = cls_dir / "intent.joblib"
            models[lang] = _LanguageModels(
                fixed_intent=(metrics.get("intent") or {}).get("fixed"),
                intent=DocumentLabelModel.load(intent_path, encoder)
                if intent_path.is_file()
                else None,
                labels=labels,
            )
        return cls(version=version, use_case=use_case, models=models, detector=detector)

    def _metadata(self, started: float) -> ResponseMetadata:
        return ResponseMetadata(
            model_version=self.version,
            use_case=self.use_case.name,
            processing_time_ms=round((time.perf_counter() - started) * 1000.0, 2),
        )

    def _empty(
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
            metadata=self._metadata(started),
        )

    def predictions(
        self, request: InferenceRequest, language: LanguageCode
    ) -> tuple[IntentCandidate | None, dict[str, Prediction]]:
        """The intent and each applicable label's prediction (with its source) for a
        language this version serves; used by `parse` and by the document scorecard."""
        models = self.models[language]
        values: dict[str, str | None] = {**request.fields, TEXT_FIELD: request.text}
        intent: IntentCandidate | None = None
        if models.fixed_intent is not None:
            intent = IntentCandidate(name=models.fixed_intent, confidence=1.0)
        elif models.intent is not None:
            found = models.intent.predict(request.text)
            if found is not None:
                intent = IntentCandidate(name=found[0], confidence=found[1] or 1.0)

        predictions: dict[str, Prediction] = {}
        if intent is not None:
            for label in self.use_case.labels:
                model = models.labels.get(label.name)
                if model is None or not applies(label, intent.name):
                    continue
                text = label_input_text(values, self.use_case.label_input(label.name))
                if (found := model.predict(text)) is not None:
                    predictions[label.name] = found

        return intent, predictions

    def parse(
        self, request: InferenceRequest, *, detector: LanguageDetector | None = None
    ) -> InferenceResponse:
        started = time.perf_counter()
        unknown = sorted(set(request.fields) - set(self.use_case.input_fields))
        if unknown:
            raise UnknownInputFieldError(f"unknown input field: {', '.join(unknown)}")

        lang: LanguageCode | None = request.language
        if lang is not None:
            detected = DetectedLanguage(code=lang, confidence=1.0)
        else:
            det_service = detector or self._detector
            if det_service is None:
                raise RuntimeError("language detector unavailable")
            det = det_service.detect(request.text)
            if det.language is None:
                code = DetectedLanguage(code=det.status, confidence=det.confidence)
                return self._empty(request, code, started)
            lang = det.language
            detected = DetectedLanguage(code=lang, confidence=det.confidence)
        models = self.models.get(lang)
        if models is None:
            return self._empty(request, detected, started)

        intent, predictions = self.predictions(request, lang)

        slots: dict[str, SlotValue] = {}
        for slot in self.use_case.slots.get(intent.name, []) if intent is not None else []:
            label_name = next((n for n in slot.accepted_labels if n in predictions), None)
            if label_name is not None:
                value, confidence, source = predictions[label_name]
                slots[slot.name] = SlotValue(
                    value=value,
                    type="label",
                    required=slot.required,
                    status=SlotStatus.FILLED,
                    source="default" if source == "default" else "label",
                    confidence=confidence,
                )
            else:
                slots[slot.name] = SlotValue(
                    type="label" if slot.accepted_labels else "entity",
                    required=slot.required,
                    status=SlotStatus.EMPTY,
                    reason=BELOW_THRESHOLD if slot.accepted_labels else ENTITY_NOT_TRAINED,
                )
        missing = [
            name for name, s in slots.items() if s.required and s.status is not SlotStatus.FILLED
        ]
        return InferenceResponse(
            text=request.text,
            language=detected,
            intent=intent,
            intents=[intent] if intent is not None and request.options.include_intents else [],
            entities=[],
            slots=slots if request.options.include_slots else {},
            labels=[MessageLabel(name=n, value=p[0]) for n, p in predictions.items()],
            missing_slots=missing if request.options.include_slots else [],
            metadata=self._metadata(started),
        )
