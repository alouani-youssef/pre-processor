from typing import Any

from app.core.contracts import Entity


def make_entity(
    extractor: str, type_: str, text: str, start: int, end: int, value: Any, **meta: Any
) -> Entity:
    return Entity(
        type=type_,
        raw=text[start:end],
        value=value,
        start=start,
        end=end,
        extractor=extractor,
        metadata=meta,
    )
