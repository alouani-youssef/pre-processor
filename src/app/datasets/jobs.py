"""Job description cases: loading, a leak-free train/eval split, and dataset preparation.

A case is `jobs/<lang>/cases/<id>.json` = `{"id", "input": {"title", "description"},
"expected": {...}}`. This is data tooling: the engine itself knows nothing about jobs.
"""

import hashlib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

import yaml
from rapidfuzz import fuzz

from app.documents import (
    LEFT_BOUNDARY,
    RIGHT_BOUNDARY,
    DocDataset,
    DocEntity,
    DocExample,
    DocSegment,
    Segment,
    dump_document_dataset,
    segment,
)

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


# --- dataset preparation (J0) ----------------------------------------------------------------

SEGMENT_LABELS = (
    "about",
    "responsibilities",
    "req_main",
    "req_must",
    "req_nice",
    "benefits",
    "location",
    "compensation",
    "apply",
    "noise",
)
# Aliases that are also ordinary words; they count only as written, in requirement lines.
AMBIGUOUS_ALIASES = frozenset(
    {"go", "rust", "swift", "react", "dart", "r", "c", "spring", "express", "rails"}
    | {"agents", "agent", "llm", "llms", "rest", "evaluation", "evals", "lambda"}
)
MAX_ALIAS_WORDS = 3
KIND_ORDER = ("main", "must", "nice")
# First match wins, on the segment's heading (casefolded, curly apostrophes straightened).
HEADING_KEYWORDS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("nice to have", "bonus", "preferred", "plus"), "req_nice"),
    (
        ("requirement", "qualification", "must have", "you have", "looking for", "skills"),
        "req_must",
    ),
    (
        ("responsibilit", "what you'll do", "what you will do", "day to day", "the role"),
        "responsibilities",
    ),
    (("benefit", "perks", "we offer", "what you get", "why join"), "benefits"),
    (("salary", "compensation", "pay"), "compensation"),
    (("location",), "location"),
    (("apply", "how to"), "apply"),
)
INTENT = "job.posting"
LABEL_FIELDS = {"role_kind": "roleKind", "seniority": "seniority", "sponsorship": "sponsorship"}


@dataclass
class PrepReport:
    train: int
    eval: int
    unaligned: list[tuple[str, str]]
    train_codes: int
    eval_only_codes: list[str]


def _find(text: str, needle: str, segments: Sequence[Segment] | None) -> int | None:
    """Where a requirement text occurs, with the dictionary matcher's boundaries.

    Preference: exact case inside a non-heading segment, any case inside one, then the first
    exact-case match, then the first match of any case.
    """
    body = re.escape(needle)
    patterns = [
        re.compile(LEFT_BOUNDARY + body + RIGHT_BOUNDARY, flags)
        for flags in (re.NOFLAG, re.IGNORECASE)
    ]
    found = [[m.start() for m in p.finditer(text)] for p in patterns]
    for starts in found:
        for start in starts:
            if any(s.kind != "heading" and s.start <= start < s.end for s in segments or []):
                return start
    for starts in found:
        if starts:
            return starts[0]
    return None


def align_requirements(case: JobCase, segments: list[Segment]) -> tuple[list[DocEntity], list[str]]:
    entities: list[DocEntity] = []
    unaligned: list[str] = []
    for req in case.expected.get("requirements") or []:
        text = req["text"]
        attributes = {k: req.get(k) for k in ("kind", "group", "years")}
        found: tuple[Literal["title", "text"], str, int] | None = None
        start = _find(case.description, text, segments)
        if start is not None:
            found = ("text", case.description, start)
        else:
            start = _find(case.title, text, None)
            if start is not None:
                found = ("title", case.title, start)
        if found is None:
            unaligned.append(text)
            continue
        field, source, start = found
        end = start + len(text)
        entities.append(
            DocEntity(
                type="skills",
                field=field,
                start=start,
                end=end,
                value=source[start:end],
                normalized=req.get("code"),
                attributes=attributes,
            )
        )
    return entities, unaligned


def _heading_label(heading: str | None) -> str:
    key = (heading or "").casefold().replace("’", "'")
    for words, label in HEADING_KEYWORDS:
        if any(w in key for w in words):
            return label
    return "about"


def prelabel_segments(segments: list[Segment], entities: list[DocEntity]) -> list[DocSegment]:
    out = []
    for s in segments:
        kinds = Counter(
            e.attributes.get("kind")
            for e in entities
            if e.field == "text"
            and s.start <= e.start < s.end
            and e.attributes.get("kind") in KIND_ORDER
        )
        if s.kind != "heading" and kinds:
            kind = max(kinds, key=lambda k: (kinds[k], -KIND_ORDER.index(str(k))))
            label = f"req_{kind}"
        else:
            label = _heading_label(s.heading)
        out.append(DocSegment(start=s.start, end=s.end, label=label))
    return out


def seed_skills(cases: Sequence[JobCase]) -> dict[str, dict[str, list[str]]]:
    spellings: dict[str, dict[str, str]] = defaultdict(dict)  # code -> casefold -> first spelling
    for case in cases:
        for req in case.expected.get("requirements") or []:
            code = req.get("code")
            text = req["text"].strip()
            if code and len(text.split()) <= MAX_ALIAS_WORDS and " / " not in text:
                spellings[code].setdefault(text.casefold(), text)
    out = {}
    for code in sorted(spellings):
        aliases = [spellings[code][k] for k in sorted(spellings[code])]
        out[code] = {
            "aliases": aliases,
            "ambiguous_aliases": [a for a in aliases if a.casefold() in AMBIGUOUS_ALIASES],
        }
    return out


def to_example(case: JobCase) -> tuple[DocExample, list[str]]:
    segments = segment(case.description)
    entities, unaligned = align_requirements(case, segments)
    example = DocExample(
        id=case.id,
        title=case.title,
        text=case.description,
        intent=INTENT,
        labels={
            k: str(case.expected[v])
            for k, v in LABEL_FIELDS.items()
            if case.expected.get(v) is not None
        },
        segments=prelabel_segments(segments, entities),
        entities=entities,
        expected=case.expected,
    )
    return example, unaligned


def _dataset(split: str, examples: list[DocExample]) -> DocDataset:
    return DocDataset(
        name=f"job_description_{split}",
        version="1.0",
        language="en",
        kind="document",
        domain="job_description",
        examples=examples,
    )


def _codes(cases: Sequence[JobCase]) -> set[str]:
    return {r["code"] for c in cases for r in c.expected.get("requirements") or [] if r.get("code")}


def prepare_jobs(cases_dir: Path, out_dir: Path, eval_size: int = 24) -> PrepReport:
    cases = load_cases(cases_dir)
    train_ids, eval_ids = split_cases(cases, eval_size)
    by_id = {c.id: c for c in cases}
    unaligned: list[tuple[str, str]] = []
    built: dict[str, list[DocExample]] = {}
    for split, ids in (("train", train_ids), ("eval", eval_ids)):
        built[split] = []
        for id_ in ids:
            example, missing = to_example(by_id[id_])
            built[split].append(example)
            unaligned.extend((id_, text) for text in missing)
        dump_document_dataset(_dataset(split, built[split]), out_dir / "en" / f"{split}.yaml")

    train_cases = [by_id[i] for i in train_ids]
    skills = seed_skills(train_cases)
    skills_path = out_dir / "dictionaries" / "skills.yaml"
    skills_path.parent.mkdir(parents=True, exist_ok=True)
    skills_path.write_text(
        yaml.safe_dump({"skills": skills}, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    report = PrepReport(
        train=len(train_ids),
        eval=len(eval_ids),
        unaligned=unaligned,
        train_codes=len(skills),
        eval_only_codes=sorted(_codes([by_id[i] for i in eval_ids]) - set(skills)),
    )
    (out_dir / "en" / "prep_report.json").write_text(
        json.dumps(asdict(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
