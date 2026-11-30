"""Map Duckling items to typed entities (design: 2026-11-30-duckling-adapter-design.md).

Dates and times are read from Duckling's local ISO string (already resolved in the
request's timezone); Python never converts timezones. Interval `to` ends are exclusive
in Duckling and are made inclusive by subtracting one unit of their grain.
"""

import re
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


_DAY = timedelta(days=1)
_PM = re.compile(r"\b(?:pm|p\.m\.)", re.IGNORECASE)
_AM = re.compile(r"\b(?:am|a\.m\.)", re.IGNORECASE)


def _bounds(value: dict[str, Any]) -> tuple[datetime | None, datetime | None, str]:
    """Interval ends as inclusive local datetimes, plus the grain.

    Duckling's `to` is exclusive only in a closed interval ("to 8:30 PM" → 20:31);
    in an open one ("until Friday", "before 7pm") it is the stated point itself.
    """
    lo, hi = value.get("from"), value.get("to")
    start = _local(lo["value"]) if lo else None
    stop = _local(hi["value"]) if hi else None
    if start is not None and stop is not None and hi is not None:
        stop = _minus_one_grain(stop, hi["grain"])
    grain = (lo or hi or {}).get("grain", "day")
    return start, stop, grain


def _is_time_range(start: datetime | None, stop: datetime | None, grain: str) -> bool:
    """Sub-day grain and shorter than a day; longer spans ("this weekend") are date ranges."""
    if grain not in _TIME_GRAINS:
        return False
    return start is None or stop is None or stop - start < _DAY


def _interval(item: dict[str, Any], text: str) -> list[Entity]:
    start, stop, grain = _bounds(item["value"])
    if _is_time_range(start, stop, grain):
        rng = {"from": _time(start) if start else None, "to": _time(stop) if stop else None}
        meta: dict[str, Any] = {"part": "range", "grain": grain}
        if _meridiem_slip(item["body"], start, stop):
            meta["ambiguous_meridiem"] = True
        day = start or stop
        assert day is not None
        return [
            _entity(item, text, "time", rng, **meta),
            _entity(item, text, "date", _date(day), part="date", grain="day"),
        ]
    rng = {"from": _date(start) if start else None, "to": _date(stop) if stop else None}
    return [_entity(item, text, "date", rng, part="range", grain=grain)]


def _meridiem_slip(body: str, start: datetime | None, stop: datetime | None) -> bool:
    """Duckling reads "between 7 and 9 PM" as 07:00-21:00: pm only on the right, a morning
    start, and an afternoon end at least 12 hours later."""
    if start is None or stop is None or not _PM.search(body) or _AM.search(body):
        return False
    return start.hour < 12 <= stop.hour and start.hour + 12 <= stop.hour


def to_entities(item: dict[str, Any], text: str) -> list[Entity]:
    """Typed entities for one Duckling item; unsupported dimensions yield nothing."""
    if item["dim"] == "number":
        return _number(item, text)
    if item["dim"] == "time":
        if item["value"].get("type") == "interval":
            return _interval(item, text)
        return _point(item, text)
    return []


# Tried in order: the first connector that occurs wins. "au" / "to" / "until" outrank "à" /
# "-", so "du 5 décembre à 19h au 6 décembre à 20h" splits at "au", not inside "5 décembre à 19h".
_CONNECTORS: dict[str, list[re.Pattern[str]]] = {
    "en": [
        re.compile(p, re.IGNORECASE) for p in (r"\s+(?:until|till|to)\s+", r"\s+and\s+", r"\s*-\s*")
    ],
    "fr": [
        re.compile(p, re.IGNORECASE)
        for p in (r"\s+(?:jusqu'à|jusqu’à|au)\s+", r"\s+(?:à|et)\s+", r"\s*-\s*")
    ],
}
_LEADING: dict[str, re.Pattern[str]] = {
    "en": re.compile(r"\b(?:from|between)\s+", re.IGNORECASE),
    "fr": re.compile(r"\b(?:de|du|des|entre)\s+", re.IGNORECASE),
}


def interval_endpoints(item: dict[str, Any], text: str, language: str) -> list[Entity]:
    """The two ends of a closed interval as separate candidates.

    Values come from the interval itself (never re-parsed out of context); the
    connector split ("to", "à", "-") only locates each end's offsets in the text.
    """
    if item["dim"] != "time" or item["value"].get("type") != "interval":
        return []
    start, stop, grain = _bounds(item["value"])
    if start is None or stop is None:
        return []
    as_time = _is_time_range(start, stop, grain)
    fmt = _time if as_time else _date
    body, base = item["body"], item["start"]
    match = next((m for p in _CONNECTORS[language] if (m := p.search(body))), None)
    if match is None:
        return []
    left_lo = 0
    for lead in _LEADING[language].finditer(body, 0, match.start()):
        left_lo = lead.end()
    sides = (("from", left_lo, match.start(), start), ("to", match.end(), len(body), stop))
    out: list[Entity] = []
    for side, lo, hi, value in sides:
        segment = body[lo:hi]
        lo += len(segment) - len(segment.lstrip())
        hi -= len(segment) - len(segment.rstrip())
        if lo >= hi:
            return []
        span = {**item, "start": base + lo, "end": base + hi}
        out.append(
            _entity(
                span,
                text,
                "time" if as_time else "date",
                fmt(value),
                part="endpoint",
                side=side,
                grain=grain,
            )
        )
    return out
