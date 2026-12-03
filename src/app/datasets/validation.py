"""Validate an annotated dataset against the ontology and docs/annotation-guidelines.md.

Every problem is collected, never raised: a malformed file is reported (`structure`), not a
crash. Errors block training; warnings do not.
"""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from app.core.contracts import NONE_INTENT, EntityDefinition, UseCase

Severity = Literal["error", "warning"]
Check = Callable[[Any], bool]


@dataclass(frozen=True)
class Issue:
    severity: Severity
    code: str
    example_id: str | None
    message: str


# --- structure helpers -------------------------------------------------------------------


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool)


def dataset_header(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict) and isinstance(raw.get("dataset"), dict):
        header: dict[str, Any] = raw["dataset"]
        return header
    return None


def examples_of(raw: Any) -> list[dict[str, Any]]:
    """The well-formed examples of a dataset; anything else is skipped (and reported by
    `validate`)."""
    header = dataset_header(raw)
    examples = header.get("examples") if header else None
    if not isinstance(examples, list):
        return []
    return [e for e in examples if isinstance(e, dict)]


# --- normalized formats (guidelines §4) ----------------------------------------------------


def _iso_date(v: Any) -> date | None:
    try:
        return date.fromisoformat(v) if isinstance(v, str) and len(v) == 10 else None
    except ValueError:
        return None


def _hhmm(v: Any) -> bool:
    if not (isinstance(v, str) and len(v) == 5 and v[2] == ":"):
        return False
    hh, mm = v[:2], v[3:]
    return hh.isdigit() and mm.isdigit() and int(hh) < 24 and int(mm) < 60


def _date(v: Any) -> bool:
    if isinstance(v, dict) and set(v) == {"from", "to"}:
        ends = [x for x in (v["from"], v["to"]) if x is not None]
        if not ends or not all(_iso_date(x) for x in ends):
            return False
        start, stop = _iso_date(v["from"]), _iso_date(v["to"])
        return start is None or stop is None or start <= stop
    return _iso_date(v) is not None


def _time(v: Any) -> bool:
    # Time ranges may cross midnight ("de 23h à 1h"), so their ends are not ordered.
    if isinstance(v, dict) and set(v) == {"from", "to"}:
        ends = [x for x in (v["from"], v["to"]) if x is not None]
        return bool(ends) and all(_hhmm(x) for x in ends)
    return _hhmm(v)


def _number(v: Any) -> bool:
    return _is_int(v) or (isinstance(v, dict) and set(v) == {"min"} and _is_int(v["min"]))


def _rating(v: Any) -> bool:
    return (
        isinstance(v, dict)
        and set(v) == {"value", "scale"}
        and _is_number(v["value"])
        and _is_int(v["scale"])
        and v["scale"] >= 1
        and 0 <= v["value"] <= v["scale"]
    )


def _phone(v: Any) -> bool:
    return isinstance(v, str) and v[:1] == "+" and v[1:].isdigit() and 7 <= len(v) - 1 <= 15


_FORMATS: dict[str, Check] = {
    "number": _number,
    "date": _date,
    "time": _time,
    "rating": _rating,
    "phone": _phone,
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


# --- validation ----------------------------------------------------------------------------

Add = Callable[["Severity", str, Any, str], None]


def validate(raw: Any, use_case: UseCase) -> list[Issue]:
    issues: list[Issue] = []

    def add(severity: Severity, code: str, example_id: Any, message: str) -> None:
        eid = example_id if isinstance(example_id, str) else None
        issues.append(Issue(severity, code, eid, message))

    header = dataset_header(raw)
    if header is None:
        add("error", "structure", None, "the file must contain a `dataset:` mapping")
        return issues
    _check_header(header, use_case, add)

    examples = header.get("examples")
    if not isinstance(examples, list):
        add("error", "structure", None, "`examples` must be a list")
        return issues

    entities = {e.name: e for e in use_case.entities}
    labels = {lb.name: lb for lb in use_case.labels}
    intents = {i.name for i in use_case.intents}
    role_types = _role_types(use_case, entities)

    ids = Counter(e["id"] for e in examples if isinstance(e, dict) and isinstance(e.get("id"), str))
    for example_id, n in ids.items():
        if n > 1:
            add("error", "duplicate_id", example_id, f"id used {n} times")
    seen_text: dict[str, Any] = {}

    for position, e in enumerate(examples):
        if not isinstance(e, dict):
            add("error", "structure", None, f"example #{position} is not a mapping")
            continue
        eid = e.get("id")
        missing = [f for f in ("id", "intent", "text") if not isinstance(e.get(f), str)]
        if missing:
            add(
                "error",
                "structure",
                eid,
                f"example #{position}: {', '.join(missing)} must be present and a string",
            )
            continue
        text = e["text"]
        if text in seen_text:
            add("warning", "duplicate_text", eid, f"same text as {seen_text[text]}")
        else:
            seen_text[text] = eid
        if e["intent"] not in intents:
            add("error", "unknown_intent", eid, f"intent {e['intent']!r} is not declared")
        annotations = e.get("entities") or []
        if not isinstance(annotations, list):
            add("error", "structure", eid, "`entities` must be a list")
            continue
        if e["intent"] == NONE_INTENT and annotations:
            add("warning", "none_with_entities", eid, "`none` examples should carry no annotations")
        _check_annotations(e["id"], text, annotations, entities, labels, role_types, add)
    return issues


def _check_header(header: dict[str, Any], use_case: UseCase, add: Add) -> None:
    for field in ("language", "reference_time", "reference_timezone"):
        if not header.get(field):
            add("error", "header", None, f"missing `{field}`")
    version = header.get("version")
    if not (isinstance(version, str) and version):
        add(
            "error",
            "header",
            None,
            f"`version` must be a non-empty string (quote it: '1.5'), got {version!r}",
        )
    language = header.get("language")
    if isinstance(language, str) and language and language not in use_case.languages:
        add("error", "header", None, f"language {language!r} is not one of {use_case.languages}")
    schema = header.get("entity_schema")
    if not isinstance(schema, dict):
        add("error", "header", None, "`entity_schema` must be a mapping with `name` and `version`")
        return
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


def _role_types(use_case: UseCase, entities: dict[str, EntityDefinition]) -> dict[str, set[str]]:
    """Role slot name → the entity types it may hold."""
    out: dict[str, set[str]] = {}
    for slots in use_case.slots.values():
        for slot in slots:
            if slot.accepts_roles:
                out.setdefault(slot.name, set()).update(
                    entities[name].type for name in slot.accepted_entities if name in entities
                )
    return out


def _check_annotations(
    eid: str,
    text: str,
    annotations: list[Any],
    entities: dict[str, EntityDefinition],
    labels: dict[str, Any],
    role_types: dict[str, set[str]],
    add: Add,
) -> None:
    # `modification_field` names the entity that a before/after value holds.
    fields = {
        a.get("normalized", a.get("value"))
        for a in annotations
        if isinstance(a, dict) and a.get("type") == "modification_field"
    }
    spans: list[tuple[int, int, str]] = []
    for a in annotations:
        if not isinstance(a, dict) or not isinstance(a.get("type"), str):
            add("error", "structure", eid, f"annotation {a!r} needs a string `type`")
            continue
        type_ = a["type"]
        value = a.get("value")
        if not isinstance(value, str):
            add("error", "structure", eid, f"{type_}: `value` must be a string, got {value!r}")
            continue
        has_offsets = "start" in a or "end" in a
        if type_ in labels:
            if has_offsets:
                add("error", "label_offsets", eid, f"label {type_} must not carry start/end")
            if a.get("normalized", value) not in labels[type_].allowed_values:
                add("error", "label_value", eid, f"{type_} value {value!r} is not allowed")
            continue
        if type_ not in entities and type_ not in role_types:
            add("error", "undeclared_type", eid, f"type {type_!r} is not declared")
            continue
        if not has_offsets:
            add("error", "missing_offsets", eid, f"{type_} {value!r} has no start/end")
            continue
        start, end = a.get("start"), a.get("end")
        if not (
            isinstance(start, int)
            and isinstance(end, int)
            and _is_int(start)
            and _is_int(end)
            and 0 <= start < end <= len(text)
        ):
            add(
                "error",
                "bad_offsets",
                eid,
                f"{type_} [{start!r}:{end!r}] must be integers, 0 <= start < end <= {len(text)}",
            )
            continue
        if text[start:end] != value:
            add(
                "error",
                "span_mismatch",
                eid,
                f"{type_} [{start}:{end}] is {text[start:end]!r}, not {value!r}",
            )
        spans.append((start, end, type_))
        if "normalized" in a:
            _check_normalized(eid, type_, value, a["normalized"], entities, role_types, fields, add)

    spans.sort()
    for (a0, a1, at), (b0, b1, bt) in zip(spans, spans[1:], strict=False):
        if b0 < a1:
            add("error", "overlap", eid, f"{at} [{a0}:{a1}] overlaps {bt} [{b0}:{b1}]")


def _check_normalized(
    eid: str,
    type_: str,
    value: str,
    normalized: Any,
    entities: dict[str, EntityDefinition],
    role_types: dict[str, set[str]],
    fields: set[Any],
    add: Add,
) -> None:
    if type_ in role_types:
        # The paired modification_field label names the type; otherwise any accepted type.
        named = {entities[f].type for f in fields if isinstance(f, str) and f in entities}
        candidates = (named or role_types[type_]) - {"person", "text"}
        fits = any(_FORMATS[t](normalized) for t in candidates if t in _FORMATS)
        # Text-shaped types are checked against the span itself, never "any string".
        fits = (
            fits
            or ("email" in candidates and "@" in value and normalized == value.lower())
            or (
                "reference" in candidates and normalized == value.upper() and value != value.lower()
            )
        )
        if candidates and not fits:
            add(
                "error",
                "normalized",
                eid,
                f"{type_} normalized {normalized!r} fits none of {sorted(candidates)}",
            )
        return
    definition = entities[type_]
    if definition.type == "person":
        add("warning", "normalized", eid, f"{type_} ({definition.type}) needs no normalized")
    elif definition.type == "text":
        # Text has no universal canonical format; use-case-specific normalized values are
        # permitted and intentionally left opaque to the shared validator.
        return
    elif not _format_ok(definition, value, normalized):
        add(
            "error",
            "normalized",
            eid,
            f"{type_} normalized {normalized!r} is not a valid {definition.type}",
        )


def validate_split(train: Any, eval_: Any) -> list[Issue]:
    """Eval examples must never repeat a training message."""
    train_texts = {e["text"] for e in examples_of(train) if isinstance(e.get("text"), str)}
    return [
        Issue(
            "error",
            "train_eval_overlap",
            e["id"] if isinstance(e.get("id"), str) else None,
            "same text as a training example",
        )
        for e in examples_of(eval_)
        if isinstance(e.get("text"), str) and e["text"] in train_texts
    ]
