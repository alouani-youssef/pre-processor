from enum import StrEnum
from typing import Any, Literal, Self

from pydantic import Field, model_validator

from ._base import FrozenModel


class SlotStatus(StrEnum):
    EMPTY = "empty"
    FILLED = "filled"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    NEEDS_CONFIRMATION = "needs_confirmation"


SlotSource = Literal["entity", "label", "default"]


class RejectedCandidate(FrozenModel):
    """A candidate that lost (constraint, threshold, ambiguity). Offsets are [start, end)."""

    value: Any
    start: int = Field(ge=0)
    end: int
    confidence: float | None = Field(default=None, ge=0, le=1)
    reason: str

    @model_validator(mode="after")
    def _check_span(self) -> Self:
        if self.end <= self.start:
            raise ValueError(
                f"candidate span must satisfy end > start, got [{self.start}:{self.end}]"
            )
        return self


class SlotValue(FrozenModel):
    """A resolved slot (spec §6.5). Every non-filled slot says why."""

    value: Any = None
    type: str
    required: bool
    status: SlotStatus
    source: SlotSource | None = None
    confidence: float | None = Field(default=None, ge=0, le=1)
    reason: str | None = None
    rejected: list[RejectedCandidate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _reason_when_not_filled(self) -> Self:
        if self.status is not SlotStatus.FILLED and not self.reason:
            raise ValueError(f"slot status '{self.status.value}' needs a reason")
        return self
