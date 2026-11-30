"""Duckling HTTP extractor (design: 2026-11-30-duckling-adapter-design.md).

One `/parse` call per dimension: asking for several at once lets Duckling drop
overlapping candidates (the party size in "for 4 tomorrow"). Interval ends are
re-parsed so each gets its own offsets for previous/new role slots.
"""

import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from app.core.contracts import Entity, LanguageCode, ProcessingContext
from app.core.exceptions import ExternalServiceError

from .mapping import to_entities

DEFAULT_LOCALES: dict[LanguageCode, str] = {"en": "en_US", "fr": "fr_FR"}
_CONNECTORS: dict[str, re.Pattern[str]] = {
    "en": re.compile(r"\s+(?:to|until|till|and)\s+|\s*-\s*", re.IGNORECASE),
    "fr": re.compile(r"\s+(?:à|au|jusqu'à|jusqu’à|et)\s+|\s*-\s*", re.IGNORECASE),
}
_LEADING = {
    "en": re.compile(r"^(?:from|between)\s+", re.IGNORECASE),
    "fr": re.compile(r"^(?:de|du|des|entre)\s+", re.IGNORECASE),
}


class DucklingExtractor:
    name = "duckling"

    def __init__(
        self,
        client: httpx.Client,
        base_url: str,
        locales: Mapping[LanguageCode, str] = DEFAULT_LOCALES,
        dimensions: Sequence[str] = ("number", "time"),
    ) -> None:
        self._client = client
        self._url = base_url.rstrip("/") + "/parse"
        self._locales = dict(locales)
        self._dimensions = tuple(dimensions)

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        entities: list[Entity] = []
        for dim in self._dimensions:
            for item in self._parse(text, dim, ctx):
                entities.extend(to_entities(item, text))
                if item["dim"] == "time" and item["value"].get("type") == "interval":
                    entities.extend(self._endpoints(item, text, ctx))
        return entities

    def _parse(self, text: str, dim: str, ctx: ProcessingContext) -> list[dict[str, Any]]:
        form = {
            "text": text,
            "locale": self._locales[ctx.language],
            "dims": json.dumps([dim]),
            "tz": ctx.timezone,
            "reftime": str(int(ctx.reference_time.timestamp() * 1000)),
            "latent": "false",
        }
        try:
            response = self._client.post(self._url, data=form)
            response.raise_for_status()
            items = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ExternalServiceError(
                f"duckling '{dim}' parse failed: {type(exc).__name__}"
            ) from exc
        if not isinstance(items, list):
            raise ExternalServiceError(f"duckling '{dim}' parse failed: unexpected body")
        return items

    def _endpoints(self, item: dict[str, Any], text: str, ctx: ProcessingContext) -> list[Entity]:
        """Re-parse the two sides of an interval body so each end has its own offsets."""
        body, base = item["body"], item["start"]
        grain = (item["value"].get("from") or item["value"].get("to") or {}).get("grain", "day")
        wanted = "time" if grain in {"second", "minute", "hour"} else "date"
        for match in _CONNECTORS[ctx.language].finditer(body):
            sides = (("from", 0, match.start()), ("to", match.end(), len(body)))
            found: list[Entity] = []
            for side, lo, hi in sides:
                segment = body[lo:hi]
                lead = _LEADING[ctx.language].match(segment)
                if lead:
                    lo += lead.end()
                end = self._parse_point(body[lo:hi], ctx, wanted, base + lo, text, side)
                if end is None:
                    break
                found.append(end)
            if len(found) == 2:
                return found
        return []

    def _parse_point(
        self, segment: str, ctx: ProcessingContext, wanted: str, offset: int, text: str, side: str
    ) -> Entity | None:
        if not segment.strip():
            return None
        points = [i for i in self._parse(segment, "time", ctx) if i["value"].get("type") == "value"]
        if not points:
            return None
        best = max(points, key=lambda i: i["end"] - i["start"])
        shifted = {**best, "start": best["start"] + offset, "end": best["end"] + offset}
        for entity in to_entities(shifted, text):
            if entity.type == wanted:
                meta = {**entity.metadata, "part": "endpoint", "side": side}
                return entity.model_copy(update={"metadata": meta})
        return None
