"""Duckling HTTP extractor (design: 2026-11-30-duckling-adapter-design.md).

One `/parse` call per dimension: asking for several at once lets Duckling drop
overlapping candidates (the party size in "for 4 tomorrow"). Interval ends become
their own candidates (values from the interval, offsets from the connector split)
for the previous/new role slots.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

import httpx

from app.core.contracts import Entity, LanguageCode, ProcessingContext
from app.core.exceptions import ExternalServiceError

from .mapping import interval_endpoints, to_entities

DEFAULT_LOCALES: dict[LanguageCode, str] = {"en": "en_US", "fr": "fr_FR"}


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
                entities.extend(interval_endpoints(item, text, ctx.language))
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
