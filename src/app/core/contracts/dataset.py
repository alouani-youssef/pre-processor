"""Annotated training/evaluation example schema (spec §7.3), with three value kinds."""

from typing import Any, Self

from pydantic import Field, model_validator

from ._base import FrozenModel
from .entities import EntityRole


class AnnotatedSpan(FrozenModel):
    """A value copied from the text, located by [start, end) character offsets."""

    type: str
    value: str
    start: int = Field(ge=0)
    end: int
    normalized: Any = None
    role: EntityRole | None = None


class AnnotatedLabel(FrozenModel):
    """A message-level label with no position in the text (e.g. policy_topic)."""

    type: str
    value: str
    normalized: Any = None


class DatasetExample(FrozenModel):
    id: str
    text: str
    intent: str
    entities: list[AnnotatedSpan | AnnotatedLabel] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_offsets(self) -> Self:
        for ent in self.entities:
            if not isinstance(ent, AnnotatedSpan):
                continue
            actual = self.text[ent.start : ent.end]
            if ent.end > len(self.text) or ent.end <= ent.start or actual != ent.value:
                raise ValueError(
                    f"{self.id}: span {ent.type} [{ent.start}:{ent.end}] is '{actual}', "
                    f"expected '{ent.value}'"
                )
        return self
