"""Builders for job cases in tests (the real `jobs/` folder is not in git)."""

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from app.datasets.jobs import JobCase

DEFAULTS: dict[str, Any] = {
    "openings": [],
    "roleKind": "other",
    "seniority": "unstated",
    "yearsRequired": None,
    "contractMonths": None,
    "requirements": [],
    "groups": [],
    "requiredLanguages": [],
    "sponsorship": "unstated",
    "salary": None,
    "junkFlags": [],
}


def requirement(text: str, code: str | None, kind: str = "must", **over: Any) -> dict[str, Any]:
    return {
        "text": text,
        "code": code,
        "kind": kind,
        "domain": None,
        "years": None,
        "group": None,
        **over,
    }


def make_case(
    id: str, title: str = "Engineer", description: str = "We build things.", **expected: Any
) -> JobCase:
    return JobCase(id=id, title=title, description=description, expected={**DEFAULTS, **expected})


def write_cases(directory: Path, cases: Iterable[JobCase]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    for c in cases:
        payload = {
            "id": c.id,
            "input": {"title": c.title, "description": c.description},
            "expected": c.expected,
        }
        (directory / f"{c.id}.json").write_text(json.dumps(payload), encoding="utf-8")


WORDS = (
    "alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november "
    "oscar papa quebec romeo sierra tango uniform victor whiskey xray yankee zulu amber basil "
    "cedar dune ember fjord grove heath iris jade kelp lotus maple nectar opal pine quartz "
    "reef sage thyme umber vine willow yarrow zinnia"
).split()


def distinct_words(i: int, n: int) -> str:
    """`n` words that differ enough between two values of `i` to never look near-duplicate."""
    return " ".join(WORDS[(i * 7 + k * (i + 3)) % len(WORDS)] + str(i) for k in range(n))
