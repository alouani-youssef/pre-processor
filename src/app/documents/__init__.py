"""Long-document building blocks shared by document use cases."""

from .dataset import (
    DocDataset,
    DocEntity,
    DocExample,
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
from .segmentation import Segment, segment

__all__ = [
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
    "DocSegment",
    "dump_document_dataset",
    "load_document_dataset",
    "split_issues",
]
