"""HTTP request/response schemas for `/v1`.

These are the public contract. They are mapped from the internal contracts in
`app.core.contracts` and never reuse them directly (TECHNICAL_SPECS §8).
"""

from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from app.core.contracts import DetectionStatus, LanguageCode, LanguageDetection, NormalizedText
from app.core.contracts import Token as TokenContract
from app.language.capabilities import Capability

MAX_TEXT_LENGTH = 10_000


class _Schema(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TextRequest(_Schema):
    text: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)


class CandidateLanguage(_Schema):
    code: str
    confidence: float | None


class DetectResponse(_Schema):
    status: DetectionStatus
    language: LanguageCode | None
    confidence: float | None
    candidates: list[CandidateLanguage]

    @classmethod
    def from_detection(cls, detection: LanguageDetection) -> Self:
        return cls(
            status=detection.status,
            language=detection.language,
            confidence=detection.confidence,
            candidates=[
                CandidateLanguage(code=c.code, confidence=c.confidence)
                for c in detection.candidates
            ],
        )


class NormalizeResponse(_Schema):
    original: str
    text: str
    lowered: str
    spans: list[tuple[int, int]] = Field(
        description="spans[i] is the [start, end) range of `original` that text[i] came from"
    )

    @classmethod
    def from_normalized(cls, normalized: NormalizedText) -> Self:
        return cls(
            original=normalized.original,
            text=normalized.text,
            lowered=normalized.lowered,
            spans=list(normalized.spans),
        )


class TokenResponse(_Schema):
    """`start`/`end` are offsets in the original text; `norm_*` in the normalized text."""

    text: str
    lower: str
    start: int
    end: int
    norm_start: int
    norm_end: int
    shape: str
    prefix: str
    suffix: str
    is_alpha: bool
    is_digit: bool
    is_punct: bool
    like_num: bool
    has_vector: bool

    @classmethod
    def from_token(cls, token: TokenContract) -> Self:
        return cls.model_validate(token.model_dump())


class TokenizeResponse(_Schema):
    detection: DetectResponse
    tokens: list[TokenResponse] | None = Field(
        description="null unless detection.status is 'detected': the engine never guesses"
    )


class ProcessResponse(_Schema):
    detection: DetectResponse
    normalized: NormalizeResponse
    tokens: list[TokenResponse] | None = Field(
        description="null unless detection.status is 'detected': the engine never guesses"
    )


class LanguageInfo(_Schema):
    code: LanguageCode
    capabilities: list[Capability]


class LanguagesResponse(_Schema):
    languages: list[LanguageInfo]
