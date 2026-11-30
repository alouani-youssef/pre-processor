from typing import Literal

from pydantic import Field

from ._base import FrozenModel

LanguageCode = Literal["en", "fr"]
SUPPORTED_LANGUAGES: tuple[LanguageCode, ...] = ("en", "fr")


class DetectedLanguage(FrozenModel):
    """Detector output. `code` may name a language the engine does not support."""

    code: str
    confidence: float | None = Field(default=None, ge=0, le=1)
