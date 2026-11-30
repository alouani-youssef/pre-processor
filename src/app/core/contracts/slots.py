from enum import StrEnum
from typing import Any, Literal

from ._base import FrozenModel


class SlotStatus(StrEnum):
    EMPTY = "empty"
    FILLED = "filled"
    MISSING = "missing"
    AMBIGUOUS = "ambiguous"
    INVALID = "invalid"
    NEEDS_CONFIRMATION = "needs_confirmation"


SlotSource = Literal["entity", "label", "default"]


class SlotValue(FrozenModel):
    value: Any = None
    type: str
    required: bool
    status: SlotStatus
    source: SlotSource | None = None
