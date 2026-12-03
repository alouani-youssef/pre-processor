"""Long-document building blocks shared by document use cases."""

from .dataset import (
    DocDataset,
    DocEntity,
    DocExample,
    DocLabel,
    DocSegment,
    dump_document_dataset,
    load_document_dataset,
    split_issues,
)
from .dictionary import (
    LEFT_BOUNDARY,
    RIGHT_BOUNDARY,
    DictionaryEntry,
    DictionaryMatch,
    DictionaryMatcher,
)
from .rules import KeywordRule, KeywordRules
from .segmentation import Segment, segment

__all__ = [
    "KeywordRule",
    "KeywordRules",
    "LEFT_BOUNDARY",
    "RIGHT_BOUNDARY",
    "DictionaryEntry",
    "DictionaryMatch",
    "DictionaryMatcher",
    "Segment",
    "segment",
    "DocDataset",
    "DocEntity",
    "DocExample",
    "DocLabel",
    "DocSegment",
    "dump_document_dataset",
    "load_document_dataset",
    "split_issues",
]
