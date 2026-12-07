"""Exact, case-insensitive dictionary matching with boundaries that suit technical names.

`C++`, `C#`, `.NET`, `Node.js` and `CI/CD` match as written; `C` never matches inside `C++`
and `Go` never matches inside `Django`. Matches are leftmost-longest and never overlap.
"""

import re
from collections.abc import Sequence
from pathlib import Path

import yaml
from pydantic import Field

from app.core.contracts._base import FrozenModel

LEFT_BOUNDARY = r"(?<![A-Za-z0-9_+#.])"
RIGHT_BOUNDARY = r"(?![A-Za-z0-9_+#])"
_SPACES = re.compile(r"\s+")


class DictionaryEntry(FrozenModel):
    code: str
    aliases: list[str]
    ambiguous_aliases: list[str] = Field(default_factory=list)


class DictionaryMatch(FrozenModel):
    code: str
    start: int
    end: int
    text: str
    ambiguous: bool
    exact_case: bool  # the text equals an alias as written (whitespace aside)


def _key(alias: str) -> str:
    return _SPACES.sub(" ", alias.strip()).casefold()


class DictionaryMatcher:
    def __init__(self, entries: Sequence[DictionaryEntry]) -> None:
        self._by_key: dict[str, tuple[str, bool]] = {}
        self._spellings: dict[str, set[str]] = {}
        for entry in entries:
            ambiguous = {_key(a) for a in entry.ambiguous_aliases}
            for alias in entry.aliases:
                key = _key(alias)
                if (
                    key
                    and self._by_key.setdefault(key, (entry.code, key in ambiguous))[0]
                    == entry.code
                ):
                    self._spellings.setdefault(key, set()).add(_SPACES.sub(" ", alias.strip()))
        keys = sorted(self._by_key, key=lambda k: (-len(k), k))
        alternatives = "|".join(r"\s+".join(map(re.escape, k.split(" "))) for k in keys)
        self._pattern = (
            re.compile(f"{LEFT_BOUNDARY}(?:{alternatives}){RIGHT_BOUNDARY}", re.IGNORECASE)
            if keys
            else None
        )

    @classmethod
    def from_yaml(cls, path: Path, key: str) -> "DictionaryMatcher":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls(
            [
                DictionaryEntry(code=code, **(spec or {}))
                for code, spec in (raw.get(key) or {}).items()
            ]
        )

    def match(self, text: str) -> list[DictionaryMatch]:
        if self._pattern is None:
            return []
        out = []
        for m in self._pattern.finditer(text):
            key = _key(m.group())
            code, ambiguous = self._by_key[key]
            out.append(
                DictionaryMatch(
                    code=code,
                    start=m.start(),
                    end=m.end(),
                    text=m.group(),
                    ambiguous=ambiguous,
                    exact_case=_SPACES.sub(" ", m.group()) in self._spellings[key],
                )
            )
        return out
