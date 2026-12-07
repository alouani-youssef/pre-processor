"""Keyword rules that predict a label from a short field (e.g. a title), verified on train.

Each rule is a case-insensitive regex and the value it implies; the first enabled rule that
fires wins. `fit` measures every rule on its own against training data and disables those
below the target precision or with too little support, so an inconsistent rule cannot ship.
"""

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from app.core.contracts._base import FrozenModel


class KeywordRule(FrozenModel):
    pattern: str
    value: str


class KeywordRules:
    def __init__(self, rules: Sequence[KeywordRule]) -> None:
        self.rules = list(rules)
        self._compiled = [(re.compile(r.pattern, re.IGNORECASE), r) for r in self.rules]
        self._enabled: set[str] = set()

    @classmethod
    def from_yaml(cls, path: Path, key: str) -> "KeywordRules":
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return cls([KeywordRule(**r) for r in raw.get(key) or []])

    def fit(
        self,
        texts: Sequence[str],
        gold: Sequence[str],
        target: float = 0.90,
        min_support: int = 2,
    ) -> dict[str, dict[str, Any]]:
        report: dict[str, dict[str, Any]] = {}
        self._enabled = set()
        for regex, rule in self._compiled:
            hits = [g for t, g in zip(texts, gold, strict=True) if regex.search(t)]
            precision = sum(g == rule.value for g in hits) / len(hits) if hits else 0.0
            enabled = len(hits) >= min_support and precision >= target
            report[rule.pattern] = {"fired": len(hits), "precision": precision, "enabled": enabled}
            if enabled:
                self._enabled.add(rule.pattern)
        return report

    def predict(self, text: str) -> str | None:
        for regex, rule in self._compiled:
            if rule.pattern in self._enabled and regex.search(text):
                return rule.value
        return None
