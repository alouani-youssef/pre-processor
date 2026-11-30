from typing import Literal, Self

from pydantic import Field, model_validator

from ._base import FrozenModel

LanguageCode = Literal["en", "fr"]
SUPPORTED_LANGUAGES: tuple[LanguageCode, ...] = ("en", "fr")

DetectionStatus = Literal["detected", "unsupported", "uncertain"]


class DetectedLanguage(FrozenModel):
    """Detector output. `code` may name a language the engine does not support."""

    code: str
    confidence: float | None = Field(default=None, ge=0, le=1)


class LanguageDetection(FrozenModel):
    """Outcome of language identification. The engine never guesses a language."""

    status: DetectionStatus
    language: LanguageCode | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    candidates: list[DetectedLanguage] = Field(default_factory=list)

    @model_validator(mode="after")
    def _language_iff_detected(self) -> Self:
        if (self.status == "detected") != (self.language is not None):
            raise ValueError("language must be set exactly when status is 'detected'")
        return self
