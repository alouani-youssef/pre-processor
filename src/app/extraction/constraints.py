"""Entity-level constraint checks (layer 2, ARCHITECTURE §4).

Each candidate records, per ontology entity of its type, the constraints it breaks:
`metadata.fits = {"party_size": []}` fits; `{"party_size": ["max 50"]}` does not. Nothing is
removed: the slot tagger uses the flag, and slot resolution reports `invalid` later.
"""

import re
from collections.abc import Sequence
from datetime import date, time
from typing import Any
from zoneinfo import ZoneInfo

from app.core.contracts import (
    DateConstraints,
    Entity,
    EntityDefinition,
    NumberConstraints,
    PersonConstraints,
    PhoneConstraints,
    ProcessingContext,
    RatingConstraints,
    ReferenceConstraints,
    TextConstraints,
    TimeConstraints,
)


def _ends(value: Any) -> list[Any]:
    """A point, or the non-null ends of a {from, to} range."""
    if isinstance(value, dict) and ("from" in value or "to" in value):
        return [v for v in (value.get("from"), value.get("to")) if v is not None]
    return [value]


def _reference_date(ctx: ProcessingContext) -> date:
    return ctx.reference_time.astimezone(ZoneInfo(ctx.timezone)).date()


def _num(x: float) -> str:
    return f"{x:g}"


def _number(c: NumberConstraints, value: Any) -> list[str]:
    if not isinstance(value, int | float) or isinstance(value, bool):
        return []
    out = []
    if c.min is not None and value < c.min:
        out.append(f"min {_num(c.min)}")
    if c.max is not None and value > c.max:
        out.append(f"max {_num(c.max)}")
    if c.integer and not float(value).is_integer():
        out.append("integer")
    return out


def _date(c: DateConstraints, value: Any, ctx: ProcessingContext) -> list[str]:
    ref = _reference_date(ctx)

    def bound(b: date | str | None) -> date | None:
        return ref if b == "reference_date" else b if isinstance(b, date) else None

    lo, hi = bound(c.not_before), bound(c.not_after)
    out: list[str] = []
    for end in _ends(value):
        try:
            d = date.fromisoformat(end)
        except (TypeError, ValueError):
            continue
        if lo is not None and d < lo and f"not_before {lo}" not in out:
            out.append(f"not_before {lo}")
        if hi is not None and d > hi and f"not_after {hi}" not in out:
            out.append(f"not_after {hi}")
        msg = f"max_days_ahead {c.max_days_ahead}"
        if c.max_days_ahead is not None and (d - ref).days > c.max_days_ahead and msg not in out:
            out.append(msg)
    return out


def _time(c: TimeConstraints, value: Any) -> list[str]:
    out: list[str] = []
    for end in _ends(value):
        try:
            t = time.fromisoformat(end)
        except (TypeError, ValueError):
            continue
        if c.between is not None:
            lo, hi = (time.fromisoformat(x) for x in c.between)
            msg = f"between {c.between[0]}-{c.between[1]}"
            if not lo <= t <= hi and msg not in out:
                out.append(msg)
        if c.step_minutes is not None:
            msg = f"step_minutes {c.step_minutes}"
            if (t.hour * 60 + t.minute) % c.step_minutes and msg not in out:
                out.append(msg)
    return out


def _phone(c: PhoneConstraints | None, entity: Entity) -> list[str]:
    out = []
    if entity.metadata.get("valid") is False:
        out.append("invalid phone number")
    if (
        c is not None
        and c.allowed_regions
        and entity.metadata.get("region") not in c.allowed_regions
    ):
        out.append(f"allowed_regions {', '.join(c.allowed_regions)}")
    return out


def _length(min_len: int | None, max_len: int | None, size: int, unit: str) -> list[str]:
    out = []
    if min_len is not None and size < min_len:
        out.append(f"min_{unit} {min_len}")
    if max_len is not None and size > max_len:
        out.append(f"max_{unit} {max_len}")
    return out


def violations(entity: Entity, definition: EntityDefinition, ctx: ProcessingContext) -> list[str]:
    c = definition.constraints
    value = entity.value
    if entity.type == "phone":
        return _phone(c if isinstance(c, PhoneConstraints) else None, entity)
    if entity.type == "status":
        allowed = definition.allowed_values or []
        return [] if value in allowed else ["allowed_values"]
    if isinstance(c, NumberConstraints):
        return _number(c, value)
    if isinstance(c, DateConstraints):
        return _date(c, value, ctx)
    if isinstance(c, TimeConstraints):
        return _time(c, value)
    if isinstance(c, ReferenceConstraints) and c.pattern is not None:
        return [] if isinstance(value, str) and re.fullmatch(c.pattern, value) else ["pattern"]
    if isinstance(c, RatingConstraints) and c.scales:
        scale = value.get("scale") if isinstance(value, dict) else None
        return [] if scale in c.scales else [f"scales {', '.join(map(str, c.scales))}"]
    if isinstance(c, PersonConstraints):
        text = str(value)
        return _length(c.min_tokens, c.max_tokens, len(text.split()), "tokens") + _length(
            None, c.max_length, len(text), "length"
        )
    if isinstance(c, TextConstraints):
        return _length(c.min_length, c.max_length, len(str(value)), "length")
    return []


def check(
    entities: Sequence[Entity], definitions: Sequence[EntityDefinition], ctx: ProcessingContext
) -> list[Entity]:
    """Copies of `entities` with `metadata.fits` filled for every definition of their type."""
    out = []
    for e in entities:
        fits = {d.name: violations(e, d, ctx) for d in definitions if d.type == e.type}
        out.append(e.model_copy(update={"metadata": {**e.metadata, "fits": fits}}))
    return out


__all__ = ["check", "violations"]
