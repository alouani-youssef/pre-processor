"""Intent prediction with a `none` class and a threshold: never force an intent."""

from app.core.contracts import NONE_INTENT, IntentCandidate, IntentPrediction, ProcessingContext

from .model import TextClassifier


class IntentClassifier:
    def __init__(self, model: TextClassifier, threshold: float, top_k: int = 5) -> None:
        self._model = model
        self._threshold = threshold
        self._top_k = top_k

    def predict(self, text: str, ctx: ProcessingContext | None = None) -> IntentPrediction:
        ranked = self._model.predict_proba(text)[: self._top_k]
        candidates = [IntentCandidate(name=n, confidence=min(p, 1.0)) for n, p in ranked]
        best = candidates[0]
        unknown = best.name == NONE_INTENT or best.confidence < self._threshold
        return IntentPrediction(intent=None if unknown else best, candidates=candidates)
