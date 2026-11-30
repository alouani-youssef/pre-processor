"""Duckling adapter: number, date and time candidates with typed values."""

from .extractor import DucklingExtractor
from .mapping import to_entities

__all__ = ["DucklingExtractor", "to_entities"]
