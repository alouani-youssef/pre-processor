"""FastText language detector.

Design: docs/superpowers/specs/2026-11-30-language-detection-design.md

Digits, references and emails carry no language signal but dilute FastText's
confidence, so they are masked before prediction. Confidence is relative among the
supported languages; the top label must itself be supported, and its raw score must
reach a floor. Anything else is `unsupported` or `uncertain`: the detector never guesses.
"""

from collections.abc import Sequence
from pathlib import Path

import fasttext

from app.core.contracts import DetectedLanguage, LanguageCode, LanguageDetection

_LABEL_PREFIX = "__label__"


def mask_for_detection(text: str) -> str:
    """Drop whitespace tokens containing a digit or '@'; join the rest with single spaces."""
    kept = [tok for tok in text.split() if "@" not in tok and not any(c.isdigit() for c in tok)]
    return " ".join(kept)


class FastTextDetector:
    def __init__(
        self,
        model_path: Path,
        supported: Sequence[LanguageCode] = ("en", "fr"),
        threshold: float = 0.80,
        floor: float = 0.30,
        k: int = 5,
    ) -> None:
        if not model_path.is_file():
            raise FileNotFoundError(f"FastText model not found: {model_path}")
        self._model = fasttext.load_model(str(model_path))
        self._supported: tuple[LanguageCode, ...] = tuple(supported)
        self._threshold = threshold
        self._floor = floor
        self._k = k

    def detect(self, text: str) -> LanguageDetection:
        masked = mask_for_detection(text)
        if not masked:
            return LanguageDetection(status="uncertain")

        labels, scores = self._model.predict(masked, k=self._k)
        candidates = [
            DetectedLanguage(
                code=label.removeprefix(_LABEL_PREFIX), confidence=min(float(score), 1.0)
            )
            for label, score in zip(labels, scores, strict=True)
        ]
        top = candidates[0]
        # A weak top guess is no evidence of any language ("salut" → Italian at 0.12), so the
        # floor comes first: `unsupported` means "confidently another language".
        if (top.confidence or 0.0) < self._floor:
            return LanguageDetection(status="uncertain", candidates=candidates)
        if top.code not in self._supported:
            return LanguageDetection(status="unsupported", candidates=candidates)

        supported_mass = sum(c.confidence or 0.0 for c in candidates if c.code in self._supported)
        confidence = (top.confidence or 0.0) / supported_mass
        if confidence < self._threshold:
            return LanguageDetection(
                status="uncertain", confidence=confidence, candidates=candidates
            )
        return LanguageDetection(
            status="detected",
            language=next(lang for lang in self._supported if lang == top.code),
            confidence=confidence,
            candidates=candidates,
        )
