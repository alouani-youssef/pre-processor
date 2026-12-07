"""Document labels: training rows from a document dataset, and the calibrated label model.

A label is predicted from its `input` fields. Keyword rules (if any) run first; then the
classifier, which emits its top value only at or above its CV-picked threshold. Below it the
label falls back to its `unstated` value, or to nothing.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import joblib

from app.classification.encoder import Encoder, EncoderClassifier, PooledEncoder
from app.core.contracts import NONE_INTENT, LabelDefinition, LabelInput, UseCase

from .dataset import DocDataset, DocExample, DocLabel
from .rules import KeywordRules

Source = Literal["rules", "classifier", "default"]
Prediction = tuple[str, float | None, Source]


def document_encoder(encoder: Encoder) -> Encoder:
    """The encoder document labels are trained and served with: long inputs are pooled."""
    return PooledEncoder(encoder)


def label_input_text(values: Mapping[str, str | None], label_input: LabelInput) -> str:
    """The label's input fields joined by newlines, in order; missing fields are skipped."""
    return "\n".join(v for name in label_input.fields if (v := values.get(name)))


def example_fields(example: DocExample) -> dict[str, str | None]:
    return {"text": example.text, "title": example.title}


def applies(label: LabelDefinition, intent: str) -> bool:
    if intent == NONE_INTENT:
        return False
    return not label.applies_to or intent in label.applies_to


def gold_value(example: DocExample, label: LabelDefinition) -> str | None:
    for item in example.entities:
        if isinstance(item, DocLabel) and item.type == label.name:
            # Same rule as the dataset validator: the normalized value, else the text value.
            return item.normalized if isinstance(item.normalized, str) else item.value
    return example.labels.get(label.name, label.unstated)


def label_sets(ds: DocDataset, use_case: UseCase) -> dict[str, tuple[list[str], list[str]]]:
    """Per label: (input texts, gold values) of the examples the label applies to."""
    sets: dict[str, tuple[list[str], list[str]]] = {}
    for label in use_case.labels:
        texts: list[str] = []
        values: list[str] = []
        label_input = use_case.label_input(label.name)
        for example in ds.examples:
            value = gold_value(example, label)
            if not applies(label, example.intent) or value is None:
                continue
            texts.append(label_input_text(example_fields(example), label_input))
            values.append(value)
        sets[label.name] = (texts, values)
    return sets


class DocumentLabelModel:
    def __init__(
        self,
        name: str,
        classifier: EncoderClassifier | None,
        threshold: float | None,
        rules: KeywordRules | None,
        unstated: str | None,
    ) -> None:
        self.name = name
        self.classifier = classifier
        self.threshold = threshold
        self.rules = rules
        self.unstated = unstated

    def predict(self, text: str) -> Prediction | None:
        if self.rules is not None and (value := self.rules.predict(text)) is not None:
            return value, None, "rules"
        if self.classifier is not None and self.threshold is not None:
            top, p = self.classifier.predict_proba(text)[0]
            if p >= self.threshold:
                return top, p, "classifier"
        if self.unstated is not None:
            return self.unstated, None, "default"
        return None

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if self.classifier is not None:
            self.classifier.save(_classifier_path(path))
        state: dict[str, Any] = {
            "name": self.name,
            "threshold": self.threshold,
            "rules": self.rules,
            "unstated": self.unstated,
            "has_classifier": self.classifier is not None,
        }
        joblib.dump(state, path)

    @classmethod
    def load(cls, path: Path, encoder: Encoder) -> "DocumentLabelModel":
        state: dict[str, Any] = joblib.load(path)
        classifier = (
            EncoderClassifier.load(_classifier_path(path), encoder)
            if state["has_classifier"]
            else None
        )
        return cls(state["name"], classifier, state["threshold"], state["rules"], state["unstated"])


def _classifier_path(path: Path) -> Path:
    return path.with_name(f"{path.stem}.classifier.joblib")
