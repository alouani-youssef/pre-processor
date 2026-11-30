"""spaCy tokenization in original offsets, with per-token word features."""

from collections.abc import Mapping

import spacy
from spacy.language import Language

from app.core.contracts import NormalizedText, Token

# Only the tokenizer and the vocabulary (with vectors) are needed.
_EXCLUDED_PIPES = [
    "tok2vec",
    "tagger",
    "morphologizer",
    "parser",
    "senter",
    "attribute_ruler",
    "lemmatizer",
    "ner",
]
_AFFIX = 3


class SpacyTokenizer:
    def __init__(self, models: Mapping[str, str]) -> None:
        self._models = dict(models)
        self._loaded: dict[str, Language] = {}

    def loaded(self, language: str) -> Language:
        """The spaCy pipeline for `language`, loaded on first use and then cached."""
        if language not in self._models:
            raise ValueError(f"no spaCy model for language '{language}'")
        if language not in self._loaded:
            self._loaded[language] = spacy.load(self._models[language], exclude=_EXCLUDED_PIPES)
        return self._loaded[language]

    def tokenize(self, normalized: NormalizedText, language: str) -> list[Token]:
        nlp = self.loaded(language)
        if not normalized.text:
            return []
        tokens: list[Token] = []
        for tok in nlp.make_doc(normalized.text):
            norm_start, norm_end = tok.idx, tok.idx + len(tok.text)
            start, end = normalized.to_original(norm_start, norm_end)
            tokens.append(
                Token(
                    text=tok.text,
                    lower=normalized.lowered[norm_start:norm_end],
                    start=start,
                    end=end,
                    norm_start=norm_start,
                    norm_end=norm_end,
                    shape=tok.shape_,
                    prefix=tok.text[:_AFFIX],
                    suffix=tok.text[-_AFFIX:],
                    is_alpha=tok.is_alpha,
                    is_digit=tok.is_digit,
                    is_punct=tok.is_punct,
                    like_num=tok.like_num,
                    has_vector=tok.has_vector,
                )
            )
        return tokens
