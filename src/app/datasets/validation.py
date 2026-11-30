"""Validate an annotated dataset against the ontology and docs/annotation-guidelines.md.

Every problem is collected (never stop at the first); errors block training, warnings do not.
"""

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.core.contracts import NONE_INTENT, EntityDefinition, UseCase

Severity = Literal["error", "warning"]

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_E164 = re.compile(r"^\+[1-9]\d{6,14}$")


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    example_id: str | None
    message: str


def _point_or_range(check: Callable[[Any], bool]) -> Callable[[Any], bool]:
    def ok(value: Any) -> bool:
        if isinstance(value, dict) and set(value) == {"from", "to"}:
            ends = [v for v in value.values() if v is not None]
            return bool(ends) and all(check(v) for v in ends)
        return check(value)

    return ok


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _number(v: Any) -> bool:
    return _is_int(v) or (isinstance(v, dict) and set(v) == {"min"} and _is_int(v["min"]))


def _rating(v: Any) -> bool:
    return (
        isinstance(v, dict)
        and set(v) == {"value", "scale"}
        and isinstance(v["value"], int | float)
        and _is_int(v["scale"])
    )


_FORMATS: dict[str, Callable[[Any], bool]] = {
    "number": _number,
    "date": _point_or_range(lambda v: isinstance(v, str) and bool(_DATE.match(v))),
    "time": _point_or_range(lambda v: isinstance(v, str) and bool(_TIME.match(v))),
    "rating": _rating,
    "phone": lambda v: isinstance(v, str) and bool(_E164.match(v)),
}


def _format_ok(definition: EntityDefinition, value: str, normalized: Any) -> bool:
    if definition.type == "status":
        return normalized in (definition.allowed_values or [])
    if definition.type == "email":
        return bool(normalized == value.lower())
    if definition.type == "reference":
        return bool(normalized == value.upper())
    check = _FORMATS.get(definition.type)
    return check is None or check(normalized)


def validate(raw: dict[str, Any], use_case: UseCase) -> list[Issue]:
    issues: list[Issue] = []

    def add(severity: Severity, code: str, example_id: str | None, message: str) -> None:
        issues.append(Issue(severity, code, example_id, message))

    dataset = raw.get("dataset") or {}
    for field in ("language", "reference_time", "reference_timezone"):
        if not dataset.get(field):
            add("error", "header", None, f"missing `{field}`")
    language = dataset.get("language")
    if language and language not in use_case.languages:
        add("error", "header", None, f"language {language!r} is not one of {use_case.languages}")
    schema = dataset.get("entity_schema") or {}
    if schema.get("name") != use_case.name:
        add(
            "error",
            "header",
            None,
            f"entity_schema.name {schema.get('name')!r} != {use_case.name!r}",
        )
    if schema.get("version") != use_case.version:
        add(
            "warning",
            "schema_version",
            None,
            f"entity_schema.version {schema.get('version')} != ontology version {use_case.version}",
        )

    entities = {e.name: e for e in use_case.entities}
    labels = {lb.name: lb for lb in use_case.labels}
    intents = {i.name for i in use_case.intents}
    roles = {s.name for slots in use_case.slots.values() for s in slots if s.accepts_roles}
    examples = dataset.get("examples") or []

    for example_id, n in Counter(e.get("id") for e in examples).items():
        if n > 1:
            add("error", "duplicate_id", example_id, f"id used {n} times")
    seen_text: dict[str, str] = {}

    for e in examples:
        eid, text = e.get("id"), e.get("text", "")
        if text in seen_text:
            add("warning", "duplicate_text", eid, f"same text as {seen_text[text]}")
        else:
            seen_text[text] = eid
        if e.get("intent") not in intents:
            add("error", "unknown_intent", eid, f"intent {e.get('intent')!r} is not declared")
        annotations = e.get("entities") or []
        if e.get("intent") == NONE_INTENT and annotations:
            add("warning", "none_with_entities", eid, "`none` examples should carry no annotations")

        spans: list[tuple[int, int, str]] = []
        for a in annotations:
            type_, value = a.get("type"), str(a.get("value", ""))
            has_offsets = "start" in a and "end" in a
            if type_ in labels:
                if has_offsets:
                    add("error", "label_offsets", eid, f"label {type_} must not carry start/end")
                allowed = labels[type_].allowed_values
                if a.get("normalized", value) not in allowed:
                    add("error", "label_value", eid, f"{type_} value {value!r} is not allowed")
                continue
            if type_ not in entities and type_ not in roles:
                add("error", "undeclared_type", eid, f"type {type_!r} is not declared")
                continue
            if not has_offsets:
                add("error", "missing_offsets", eid, f"{type_} {value!r} has no start/end")
                continue
            start, end = a["start"], a["end"]
            if text[start:end] != value:
                add(
                    "error",
                    "span_mismatch",
                    eid,
                    f"{type_} [{start}:{end}] is {text[start:end]!r}, not {value!r}",
                )
            spans.append((start, end, type_))
            if "normalized" not in a:
                continue
            normalized = a["normalized"]
            if type_ in roles:
                if not any(check(normalized) for check in _FORMATS.values()) and not isinstance(
                    normalized, str
                ):
                    add("error", "normalized", eid, f"{type_} normalized {normalized!r}")
                continue
            definition = entities[type_]
            if definition.type in ("person", "text"):
                add(
                    "warning", "normalized", eid, f"{type_} ({definition.type}) needs no normalized"
                )
            elif not _format_ok(definition, value, normalized):
                add(
                    "error",
                    "normalized",
                    eid,
                    f"{type_} normalized {normalized!r} is not a valid {definition.type}",
                )

        spans.sort()
        for (a0, a1, at), (b0, b1, bt) in zip(spans, spans[1:], strict=False):
            if b0 < a1:
                add("error", "overlap", eid, f"{at} [{a0}:{a1}] overlaps {bt} [{b0}:{b1}]")
    return issues


def validate_split(train: dict[str, Any], eval_: dict[str, Any]) -> list[Issue]:
    """Eval examples must never repeat a training message."""
    train_texts = {e.get("text") for e in (train.get("dataset") or {}).get("examples") or []}
    return [
        Issue("error", "train_eval_overlap", e.get("id"), "same text as a training example")
        for e in (eval_.get("dataset") or {}).get("examples") or []
        if e.get("text") in train_texts
    ]
