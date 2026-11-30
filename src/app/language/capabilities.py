"""Capability registry: what layer 0 can do for each supported language.

Support is per capability: a language can be detectable without being processable.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Literal

from app.core.contracts import LanguageCode

Capability = Literal["detection", "normalization", "tokenization"]

_LAYER0: frozenset[Capability] = frozenset({"detection", "normalization", "tokenization"})

LANGUAGE_CAPABILITIES: Mapping[LanguageCode, frozenset[Capability]] = MappingProxyType(
    {"en": _LAYER0, "fr": _LAYER0}
)
