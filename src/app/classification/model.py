"""TF-IDF (word + character n-grams) with logistic regression (spec §5.2)."""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.language.processing import normalize

_DIGITS = re.compile(r"\d+")


def prepare(text: str, mask_digits: bool = True) -> str:
    """The classifier's input: normalized and lowercased; by default every digit run becomes
    `0`, so "REF-33291" and "REF-55912" (or "4 people" and "6 people") look alike. A rating
    classifier keeps the digits: the rating *is* the digits ("4/5")."""
    lowered = normalize(text).lowered
    return _DIGITS.sub("0", lowered) if mask_digits else lowered


def _pipeline() -> Pipeline:
    features = FeatureUnion(
        [
            ("word", TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)),
        ]
    )
    # C=10: the default C=1 spreads probability over 11 intents (median top probability 0.41,
    # so a 0.5 threshold rejected 67% of real requests). C=10 gives sharper, still regularized
    # probabilities. Not tuned on the eval set; cross-validation is unreliable here because
    # the training data holds prefixed variants of the same sentences.
    model = LogisticRegression(C=10, class_weight="balanced", max_iter=2000, random_state=0)
    return Pipeline([("features", features), ("model", model)])


class TextClassifier:
    def __init__(self, pipeline: Pipeline | None = None, mask_digits: bool = True) -> None:
        self._pipeline = pipeline or _pipeline()
        self.mask_digits = mask_digits

    @property
    def labels(self) -> list[str]:
        return [str(c) for c in self._pipeline.classes_]

    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> "TextClassifier":
        if len(set(labels)) < 2:
            raise ValueError("a classifier needs at least two distinct labels")
        self._pipeline.fit([prepare(t, self.mask_digits) for t in texts], list(labels))
        return self

    def predict_proba(self, text: str) -> list[tuple[str, float]]:
        """Every label with its probability, best first."""
        probs: Any = self._pipeline.predict_proba([prepare(text, self.mask_digits)])[0]
        ranked = sorted(
            zip(self.labels, (float(p) for p in probs), strict=True), key=lambda x: -x[1]
        )
        return ranked

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"pipeline": self._pipeline, "mask_digits": self.mask_digits}, path)

    @classmethod
    def load(cls, path: Path) -> "TextClassifier":
        saved: dict[str, Any] = joblib.load(path)
        return cls(saved["pipeline"], mask_digits=saved["mask_digits"])
