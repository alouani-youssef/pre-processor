"""Map Duckling items to typed entities (design: 2026-11-30-duckling-adapter-design.md).

Dates and times are read from Duckling's local ISO string (already resolved in the
request's timezone); Python never converts timezones. Interval `to` ends are exclusive
in Duckling and are made inclusive by subtracting one unit of their grain.
"""

from datetime import datetime, timedelta
from typing import Any

from app.core.contracts import Entity

EXTRACTOR = "duckling"
_TIME_GRAINS = {"second", "minute", "hour"}
_FIXED_STEP = {
    "second": timedelta(seconds=1),
    "minute": timedelta(minutes=1),
    "hour": timedelta(hours=1),
    "day": timedelta(days=1),
    "week": timedelta(weeks=1),
}
_MONTH_STEP = {"month": 1, "quarter": 3, "year": 12}


def _minus_one_grain(dt: datetime, grain: str) -> datetime:
    """Step back one unit of `grain` (Duckling interval ends are exclusive)."""
    if grain in _FIXED_STEP:
        return dt - _FIXED_STEP[grain]
    months = dt.year * 12 + dt.month - 1 - _MONTH_STEP[grain]
    return dt.replace(year=months // 12, month=months % 12 + 1)


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def _date(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _time(dt: datetime) -> str:
    return dt.strftime("%H:%M")


def _entity(item: dict[str, Any], text: str, type_: str, value: Any, **meta: Any) -> Entity:
    start, end = item["start"], item["end"]
    return Entity(
        type=type_,
        raw=text[start:end],
        value=value,
        start=start,
        end=end,
        extractor=EXTRACTOR,
        metadata={"duckling_dim": item["dim"], "duckling_value": item["value"], **meta},
    )


def _number(item: dict[str, Any], text: str) -> list[Entity]:
    raw_value = item["value"]["value"]
    value = int(raw_value) if float(raw_value).is_integer() else float(raw_value)
    return [_entity(item, text, "number", value, part="number")]


def _point(item: dict[str, Any], text: str) -> list[Entity]:
    value = item["value"]
    grain = value["grain"]
    dt = _local(value["value"])
    out = [_entity(item, text, "date", _date(dt), part="date", grain=grain)]
    if grain in _TIME_GRAINS:
        out.append(_entity(item, text, "time", _time(dt), part="time", grain=grain))
    return out


def _interval(item: dict[str, Any], text: str) -> list[Entity]:
    value = item["value"]
    start_end = value.get("from")
    stop_end = value.get("to")
    start = _local(start_end["value"]) if start_end else None
    stop = None
    if stop_end:
        stop = _minus_one_grain(_local(stop_end["value"]), stop_end["grain"])
    grain = (start_end or stop_end or {}).get("grain", "day")

    if grain in _TIME_GRAINS:
        rng = {"from": _time(start) if start else None, "to": _time(stop) if stop else None}
        out = [_entity(item, text, "time", rng, part="range", grain=grain)]
        days = {_date(d) for d in (start, stop) if d is not None}
        if len(days) == 1:
            out.append(_entity(item, text, "date", days.pop(), part="date", grain="day"))
        return out
    rng = {"from": _date(start) if start else None, "to": _date(stop) if stop else None}
    return [_entity(item, text, "date", rng, part="range", grain=grain)]


def to_entities(item: dict[str, Any], text: str) -> list[Entity]:
    """Typed entities for one Duckling item; unsupported dimensions yield nothing."""
    if item["dim"] == "number":
        return _number(item, text)
    if item["dim"] == "time":
        if item["value"].get("type") == "interval":
            return _interval(item, text)
        return _point(item, text)
    return []
