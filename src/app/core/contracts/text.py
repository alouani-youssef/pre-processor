"""Processed-text contracts: normalized text with an offset map back to the original."""

from typing import Self

from pydantic import model_validator

from ._base import FrozenModel
from .language import LanguageCode

CharSpan = tuple[int, int]


class NormalizedText(FrozenModel):
    """`spans[i]` is the [start, end) range of `original` that normalized char `i` came from."""

    original: str
    text: str
    lowered: str
    spans: list[CharSpan]

    @model_validator(mode="after")
    def _aligned(self) -> Self:
        if not len(self.spans) == len(self.text) == len(self.lowered):
            raise ValueError("text, lowered and spans must have the same length")
        return self

    def to_original(self, start: int, end: int) -> CharSpan:
        """Map a normalized [start, end) range to its range in the original text."""
        if not 0 <= start < end <= len(self.text):
            raise ValueError(
                f"invalid normalized range [{start}:{end}] for length {len(self.text)}"
            )
        return self.spans[start][0], self.spans[end - 1][1]


class Token(FrozenModel):
    """A token with original offsets (`start`, `end`) and normalized offsets."""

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


class ProcessedText(FrozenModel):
    language: LanguageCode
    original: str
    normalized: NormalizedText
    tokens: list[Token]
