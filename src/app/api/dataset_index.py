"""Parse a dataset file once, then answer page / filter / facet queries over it.

Design: docs/superpowers/specs/2026-12-02-studio-ux-design.md §1
"""

import hashlib
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

from app.api.schemas import StudioExample, StudioIssue, StudioLabel, StudioSpan
from app.core.contracts import UseCase
from app.datasets.validation import dataset_header, examples_of, validate

IssueFilter = Literal["any", "error", "warning"]
CACHE_SIZE = 16


class DatasetNotFound(LookupError):
    """The dataset file does not exist or cannot be read."""


class DatasetUnreadable(ValueError):
    """The dataset file is not UTF-8, not YAML, or has no `dataset:` mapping."""


def _str(value: Any) -> str:
    """A string for display; YAML `null` becomes ``""`` rather than ``"None"``."""
    return "" if value is None else str(value)


def _is_offset(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _to_example(raw: dict[str, Any]) -> StudioExample | None:
    """Map a raw example; malformed ones (no `text` / `intent`) are skipped, `validate`
    reports them."""
    if "text" not in raw or "intent" not in raw:
        return None
    text = _str(raw["text"])
    spans: list[StudioSpan] = []
    labels: list[StudioLabel] = []
    annotations = raw.get("entities")
    for a in annotations if isinstance(annotations, list) else []:
        if not isinstance(a, dict):
            continue
        type_, value = _str(a.get("type")), _str(a.get("value"))
        if "start" in a and "end" in a:
            start, end = a["start"], a["end"]
            valid = (
                _is_offset(start)
                and _is_offset(end)
                and (0 <= start < end <= len(text) and text[start:end] == value)
            )
            role = a.get("role")
            spans.append(
                StudioSpan(
                    type=type_,
                    value=value,
                    start=start if _is_offset(start) else 0,
                    end=end if _is_offset(end) else 0,
                    normalized=a.get("normalized"),
                    role=None if role is None else str(role),
                    invalid=not valid,
                )
            )
        else:
            labels.append(StudioLabel(type=type_, value=value, normalized=a.get("normalized")))
    return StudioExample(
        id=_str(raw.get("id")),
        text=text,
        intent=_str(raw["intent"]),
        spans=spans,
        labels=labels,
    )


@dataclass(frozen=True)
class DatasetFilters:
    q: str | None = None
    intent: str | None = None
    entity: str | None = None
    role: str | None = None
    label: str | None = None
    issues: IssueFilter | None = None


@dataclass(frozen=True)
class DatasetIndex:
    header: dict[str, Any]
    examples: tuple[StudioExample, ...]
    issues_by_example: tuple[tuple[StudioIssue, ...], ...]
    file_issues: tuple[StudioIssue, ...]
    issue_totals: dict[str, int]
    revision: str


@dataclass
class DatasetPage:
    examples: list[tuple[StudioExample, list[StudioIssue]]]
    total: int
    total_all: int
    facets: dict[str, dict[str, int]] = field(default_factory=dict)


# --- loading and caching ---------------------------------------------------------------

_cache: OrderedDict[tuple[Any, ...], DatasetIndex] = OrderedDict()


def _stat_key(path: Path) -> tuple[int, int]:
    st = path.stat()
    return st.st_mtime_ns, st.st_size


def load_dataset_index(path: Path, def_path: Path, use_case: UseCase) -> DatasetIndex:
    """The parsed, validated dataset, re-parsed only when the file or `def.yaml` changes."""
    try:
        key = (str(path), *_stat_key(path), str(def_path), *_stat_key(def_path))
    except OSError as exc:
        raise DatasetNotFound(str(path)) from exc
    cached = _cache.get(key)
    if cached is not None:
        _cache.move_to_end(key)
        return cached
    index = _build_index(path, use_case)
    _cache[key] = index
    while len(_cache) > CACHE_SIZE:
        _cache.popitem(last=False)
    return index


def _build_index(path: Path, use_case: UseCase) -> DatasetIndex:
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise DatasetNotFound(str(path)) from exc
    try:
        raw = yaml.safe_load(content.decode("utf-8"))
    except UnicodeDecodeError as exc:
        raise DatasetUnreadable("dataset is not UTF-8") from exc
    except yaml.YAMLError as exc:
        raise DatasetUnreadable("invalid dataset YAML") from exc
    header = dataset_header(raw)
    if header is None:
        raise DatasetUnreadable("the file must contain a `dataset:` mapping")

    examples = tuple(e for e in map(_to_example, examples_of(raw)) if e is not None)
    issues = [StudioIssue(**vars(i)) for i in validate(raw, use_case)]
    served_ids = {e.id for e in examples if e.id}
    by_id: dict[str, list[StudioIssue]] = {}
    file_issues: list[StudioIssue] = []
    for issue in issues:
        if issue.example_id and issue.example_id in served_ids:
            by_id.setdefault(issue.example_id, []).append(issue)
        else:
            file_issues.append(issue)
    return DatasetIndex(
        header={k: v for k, v in header.items() if k != "examples"},
        examples=examples,
        issues_by_example=tuple(tuple(by_id.get(e.id, ())) if e.id else () for e in examples),
        file_issues=tuple(file_issues),
        issue_totals={
            "error": sum(1 for i in issues if i.severity == "error"),
            "warning": sum(1 for i in issues if i.severity == "warning"),
        },
        revision=hashlib.sha256(content).hexdigest(),
    )


# --- querying ----------------------------------------------------------------------------

Row = tuple[StudioExample, tuple[StudioIssue, ...]]


def _valid_spans(ex: StudioExample) -> list[StudioSpan]:
    return [s for s in ex.spans if not s.invalid]


def _keys(dimension: str, row: Row) -> set[str]:
    """The facet values an example contributes to one dimension."""
    ex, issues = row
    if dimension == "intents":
        return {ex.intent}
    if dimension == "entities":
        return {s.type for s in _valid_spans(ex)}
    if dimension == "roles":
        return {s.role for s in _valid_spans(ex) if s.role}
    if dimension == "labels":
        return {label.type for label in ex.labels}
    severities = {i.severity for i in issues}
    return severities | ({"any"} if severities else set())


_DIMENSION_OF = {
    "intent": "intents",
    "entity": "entities",
    "role": "roles",
    "label": "labels",
    "issues": "issues",
}


def _predicate(filters: DatasetFilters) -> dict[str, Callable[[Row], bool]]:
    """One predicate per active filter, keyed by facet dimension (`q` has none)."""
    preds: dict[str, Callable[[Row], bool]] = {}
    if filters.q:
        needle = filters.q.casefold()
        preds["q"] = lambda r: needle in r[0].text.casefold() or needle in r[0].id.casefold()
    for name, dimension in _DIMENSION_OF.items():
        value = getattr(filters, name)
        if value:
            preds[dimension] = lambda r, d=dimension, v=value: v in _keys(d, r)
    return preds


def query_dataset(
    index: DatasetIndex, filters: DatasetFilters, offset: int, limit: int
) -> DatasetPage:
    """One page of the examples matching every filter, with faceted counts."""
    rows: list[Row] = list(zip(index.examples, index.issues_by_example, strict=True))
    preds = _predicate(filters)
    matching = [r for r in rows if all(p(r) for p in preds.values())]

    facets: dict[str, dict[str, int]] = {}
    for dimension in ("intents", "entities", "roles", "labels", "issues"):
        others = [p for d, p in preds.items() if d != dimension]
        counts: dict[str, int] = (
            {"any": 0, "error": 0, "warning": 0} if dimension == "issues" else {}
        )
        for r in rows:
            if all(p(r) for p in others):
                for key in _keys(dimension, r):
                    counts[key] = counts.get(key, 0) + 1
        facets[dimension] = counts

    page = matching[offset : offset + limit]
    return DatasetPage(
        examples=[(ex, list(issues)) for ex, issues in page],
        total=len(matching),
        total_all=len(rows),
        facets=facets,
    )


__all__ = [
    "DatasetFilters",
    "DatasetIndex",
    "DatasetNotFound",
    "DatasetPage",
    "DatasetUnreadable",
    "load_dataset_index",
    "query_dataset",
]
