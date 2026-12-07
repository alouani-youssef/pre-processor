"""Precision-first calibration: a classifier emits its top label only when, on held-out folds,
predictions at that confidence reach the target precision; below it, it abstains.

A wrong value is worse than a missing one for downstream ingestion, so thresholds are picked
for precision, not accuracy.
"""

from collections.abc import Callable, Hashable, Sequence
from typing import Any, Protocol

from sklearn.model_selection import GroupKFold, KFold, StratifiedKFold

from app.classification.model import TextClassifier
from app.evaluation.calibration import DEFAULT_THRESHOLDS


class Classifier(Protocol):
    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> Any: ...

    def predict_proba(self, text: str) -> list[tuple[str, float]]: ...


ClassifierFactory = Callable[[], Classifier]


def pick_threshold(
    probs: Sequence[float],
    correct: Sequence[bool],
    target: float,
    grid: Sequence[float] = DEFAULT_THRESHOLDS,
) -> float | None:
    """Lowest threshold whose emitted predictions reach `target` precision; None = abstain."""
    for th in sorted(grid):
        emitted = [c for p, c in zip(probs, correct, strict=True) if p >= th]
        if emitted and sum(emitted) / len(emitted) >= target:
            return th
    return None


def cv_threshold(
    texts: Sequence[str],
    labels: Sequence[str],
    target: float,
    folds: int = 5,
    seed: int = 0,
    groups: Sequence[Hashable] | None = None,
    factory: ClassifierFactory = TextClassifier,
    ignore: str | None = None,
) -> float | None:
    """Out-of-fold calibration. With `groups`, items of one group never sit on both sides of a
    fold (duplicate lines, near-duplicate documents), so the threshold is not optimistic.
    Predictions of `ignore` (e.g. an "unstated" value, which asserts nothing) are left out of
    the precision, so frequent easy abstentions cannot hide wrong stated values."""
    n = len(texts)
    if n < 2:
        return None
    if groups is not None:
        k = min(folds, len(set(groups)))
        if k < 2:
            return None
        splits = GroupKFold(n_splits=k).split(list(texts), list(labels), list(groups))
    else:
        k = min(folds, n)
        counts = {lb: labels.count(lb) for lb in set(labels)}
        splitter: StratifiedKFold | KFold = (
            StratifiedKFold(n_splits=k, shuffle=True, random_state=seed)
            if min(counts.values()) >= k
            else KFold(n_splits=k, shuffle=True, random_state=seed)
        )
        splits = splitter.split(list(texts), list(labels))
    probs: list[float] = []
    correct: list[bool] = []
    for train_idx, test_idx in splits:
        fold_labels = [labels[i] for i in train_idx]
        if len(set(fold_labels)) < 2:
            continue
        clf = factory()
        clf.fit([texts[i] for i in train_idx], fold_labels)
        for i in test_idx:
            top, p = clf.predict_proba(texts[i])[0]
            if ignore is not None and top == ignore:
                continue
            probs.append(p)
            correct.append(top == labels[i])
    return pick_threshold(probs, correct, target) if probs else None


class CalibratedClassifier:
    """A classifier that emits its top label only at or above a CV-picked threshold."""

    def __init__(
        self,
        texts: Sequence[str],
        labels: Sequence[str],
        target: float,
        groups: Sequence[Hashable] | None = None,
        factory: ClassifierFactory = TextClassifier,
    ) -> None:
        self.threshold: float | None = None
        self.clf: Classifier | None = None
        if len(set(labels)) < 2:
            return
        self.clf = factory()
        self.clf.fit(texts, labels)
        self.threshold = cv_threshold(texts, labels, target, groups=groups, factory=factory)

    def predict(self, text: str) -> str | None:
        if self.clf is None or self.threshold is None:
            return None
        top, p = self.clf.predict_proba(text)[0]
        return top if p >= self.threshold else None
