"""Layer-0 text processing: normalize, then tokenize in original offsets."""

from app.core.contracts import LanguageCode, ProcessedText

from .normalization import normalize
from .tokenization import SpacyTokenizer


class TextProcessor:
    def __init__(self, tokenizer: SpacyTokenizer) -> None:
        self._tokenizer = tokenizer

    def process(self, text: str, language: LanguageCode) -> ProcessedText:
        normalized = normalize(text)
        return ProcessedText(
            language=language,
            original=text,
            normalized=normalized,
            tokens=self._tokenizer.tokenize(normalized, language),
        )
