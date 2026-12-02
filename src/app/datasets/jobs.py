"""Job description cases: loading, a leak-free train/eval split, and dataset preparation.

A case is `jobs/<lang>/cases/<id>.json` = `{"id", "input": {"title", "description"},
"expected": {...}}`. This is data tooling: the engine itself knows nothing about jobs.
"""

import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

NEAR_DUPLICATE_RATIO = 90
MIN_ROLE_CASES = 5


@dataclass(frozen=True)
class JobCase:
    id: str
    title: str
    description: str
    expected: dict[str, Any]


def load_cases(cases_dir: Path) -> list[JobCase]:
    cases = []
    for path in cases_dir.glob("*.json"):
        raw = json.loads(path.read_text(encoding="utf-8"))
        cases.append(
            JobCase(
                id=str(raw["id"]),
                title=raw["input"]["title"],
                description=raw["input"]["description"],
                expected=raw["expected"],
            )
        )
    return sorted(cases, key=lambda c: c.id)


def near_duplicate_groups(cases: Sequence[JobCase]) -> list[int]:
    """Group id per case; cases whose title + opening text are near-identical share one."""
    keys = [f"{c.title}\n{c.description[:300]}".lower() for c in cases]
    parent = list(range(len(cases)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            if fuzz.token_set_ratio(keys[i], keys[j]) >= NEAR_DUPLICATE_RATIO:
                a, b = root(i), root(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    return [root(i) for i in range(len(cases))]


def _quotas(sizes: dict[tuple[str, str], int], total: int, eval_size: int) -> dict[Any, int]:
    """Largest-remainder apportionment of `eval_size` over strata."""
    exact = {s: eval_size * n / total for s, n in sizes.items()}
    quotas = {s: int(v) for s, v in exact.items()}
    by_remainder = sorted(exact, key=lambda s: (-(exact[s] - quotas[s]), s))
    for s in by_remainder[: eval_size - sum(quotas.values())]:
        quotas[s] += 1
    return quotas


def split_cases(cases: Sequence[JobCase], eval_size: int = 24) -> tuple[list[str], list[str]]:
    """Deterministic split stratified by (seniority, role kind); near-duplicates stay together."""
    if not cases:
        return [], []
    roles = Counter(c.expected.get("roleKind") for c in cases)

    def stratum(c: JobCase) -> tuple[str, str]:
        role = str(c.expected.get("roleKind"))
        return (str(c.expected.get("seniority")), role if roles[role] >= MIN_ROLE_CASES else "rare")

    members: dict[int, list[JobCase]] = defaultdict(list)
    for case, group_id in zip(cases, near_duplicate_groups(cases), strict=True):
        members[group_id].append(case)
    groups = [sorted(m, key=lambda c: c.id) for m in members.values()]
    groups.sort(key=lambda m: hashlib.sha1(m[0].id.encode()).hexdigest())

    quotas = _quotas(Counter(stratum(c) for c in cases), len(cases), eval_size)
    taken: Counter[tuple[str, str]] = Counter()
    train: list[str] = []
    eval_: list[str] = []
    for group in groups:
        s = stratum(group[0])
        if taken[s] < quotas[s] and taken[s] + len(group) <= quotas[s] + 1:
            taken[s] += len(group)
            eval_.extend(c.id for c in group)
        else:
            train.extend(c.id for c in group)
    return sorted(train), sorted(eval_)
