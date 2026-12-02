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

__all__ = [
    "DocDataset",
    "DocEntity",
    "DocExample",
    "DocSegment",
    "dump_document_dataset",
    "load_document_dataset",
    "split_issues",
]
