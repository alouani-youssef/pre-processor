from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._base import FrozenModel

EntityRole = Literal["previous", "new"]


class Entity(FrozenModel):
    """A span found in the original text (spec §4.4). Offsets are [start, end)."""

    type: str
    raw: str
    value: Any
    start: int = Field(ge=0)
    end: int
    extractor: str
    confidence: float | None = Field(default=None, ge=0, le=1)
    role: EntityRole | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_span(self) -> Self:
        if self.end <= self.start:
            raise ValueError(f"entity span must satisfy end > start, got [{self.start}:{self.end}]")
        return self


class RejectedEntity(FrozenModel):
    """A candidate that lost an overlap; kept for diagnostics, never silently dropped."""

    entity: Entity
    reason: str
    beaten_by: Entity


class ResolvedEntities(FrozenModel):
    entities: list[Entity] = Field(default_factory=list)
    rejected: list[RejectedEntity] = Field(default_factory=list)
