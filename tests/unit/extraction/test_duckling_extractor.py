import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from app.core.contracts import ProcessingContext
from app.core.exceptions import ExternalServiceError
from app.extraction.duckling import DucklingExtractor

BASE = "http://duckling.test"
CTX = ProcessingContext(
    language="en",
    reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
    timezone="Africa/Casablanca",
    locale="en_US",
)
Responder = Callable[[str, str], list[dict[str, Any]]]


def number(body: str, start: int, value: float) -> dict[str, Any]:
    return {
        "body": body,
        "start": start,
        "end": start + len(body),
        "dim": "number",
        "value": {"type": "value", "value": value},
    }


def point(body: str, start: int, iso: str, grain: str = "minute") -> dict[str, Any]:
    return {
        "body": body,
        "start": start,
        "end": start + len(body),
        "dim": "time",
        "value": {"type": "value", "grain": grain, "value": iso},
    }


def make(respond: Responder, calls: list[dict[str, Any]] | None = None) -> DucklingExtractor:
    def handler(request: httpx.Request) -> httpx.Response:
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        if calls is not None:
            calls.append(form)
        (dim,) = json.loads(form["dims"])
        return httpx.Response(200, json=respond(form["text"], dim))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return DucklingExtractor(client, BASE)


def test_one_call_per_dimension_with_context() -> None:
    calls: list[dict[str, Any]] = []
    make(lambda text, dim: [], calls).extract("hello", CTX)
    assert [json.loads(c["dims"]) for c in calls] == [["number"], ["time"]]
    first = calls[0]
    assert first["locale"] == "en_US" and first["tz"] == "Africa/Casablanca"
    assert first["reftime"] == str(int(CTX.reference_time.timestamp() * 1000))
    assert first["latent"] == "false"


def test_french_locale() -> None:
    calls: list[dict[str, Any]] = []
    fr = CTX.model_copy(update={"language": "fr", "locale": "fr_FR"})
    make(lambda text, dim: [], calls).extract("bonjour", fr)
    assert calls[0]["locale"] == "fr_FR"


def test_number_survives_overlapping_time() -> None:
    text = "Table for 4 tomorrow at 7 PM"

    def respond(t: str, dim: str) -> list[dict[str, Any]]:
        if dim == "number":
            return [number("4", 10, 4), number("7", 24, 7)]
        return [
            point("4 tomorrow", 10, "2026-12-01T04:00:00.000+01:00", "hour"),
            point("tomorrow at 7 PM", 12, "2026-12-01T19:00:00.000+01:00", "hour"),
        ]

    entities = make(respond).extract(text, CTX)
    assert ("number", 4, 10, 11) in [(e.type, e.value, e.start, e.end) for e in entities]
    assert ("time", "19:00") in [(e.type, e.value) for e in entities]


def test_interval_endpoints_have_their_own_offsets() -> None:
    text = "move it from 7 PM to 8:30 PM"

    def respond(t: str, dim: str) -> list[dict[str, Any]]:
        if dim == "number":
            return []
        if t == text:
            return [
                {
                    "body": "from 7 PM to 8:30 PM",
                    "start": 8,
                    "end": 28,
                    "dim": "time",
                    "value": {
                        "type": "interval",
                        "from": {"grain": "minute", "value": "2026-11-30T19:00:00.000+01:00"},
                        "to": {"grain": "minute", "value": "2026-11-30T20:31:00.000+01:00"},
                    },
                }
            ]
        if t == "7 PM":
            return [point("7 PM", 0, "2026-11-30T19:00:00.000+01:00", "hour")]
        if t == "8:30 PM":
            return [point("8:30 PM", 0, "2026-11-30T20:30:00.000+01:00")]
        return []

    entities = make(respond).extract(text, CTX)
    ends = [e for e in entities if e.metadata.get("part") == "endpoint"]
    assert [(e.type, e.value, e.metadata["side"], text[e.start : e.end]) for e in ends] == [
        ("time", "19:00", "from", "7 PM"),
        ("time", "20:30", "to", "8:30 PM"),
    ]
    assert any(e.metadata.get("part") == "range" for e in entities)


def test_interval_without_split_keeps_range_only() -> None:
    text = "after 8 PM"

    def respond(t: str, dim: str) -> list[dict[str, Any]]:
        if dim == "time" and t == text:
            return [
                {
                    "body": text,
                    "start": 0,
                    "end": 10,
                    "dim": "time",
                    "value": {
                        "type": "interval",
                        "from": {"grain": "hour", "value": "2026-11-30T20:00:00.000+01:00"},
                    },
                }
            ]
        return []

    entities = make(respond).extract(text, CTX)
    assert [e.metadata["part"] for e in entities] == ["range", "date"]
    assert entities[0].value == {"from": "20:00", "to": None}


def test_http_error_raises() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with pytest.raises(ExternalServiceError, match="duckling 'number'"):
        DucklingExtractor(client, BASE).extract("4", CTX)


def test_timeout_raises() -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    client = httpx.Client(transport=httpx.MockTransport(boom))
    with pytest.raises(ExternalServiceError, match="ReadTimeout"):
        DucklingExtractor(client, BASE).extract("4", CTX)


def test_bad_body_raises() -> None:
    client = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text="quack"))
    )
    with pytest.raises(ExternalServiceError):
        DucklingExtractor(client, BASE).extract("4", CTX)


def test_name() -> None:
    assert make(lambda t, d: []).name == "duckling"
