"""Normalized value shapes shared by extractors, slots and responses."""

from pydantic import Field

from ._base import FrozenModel


class OpenBound(FrozenModel):
    """An open-ended count: ">6" → OpenBound(min=7), ">=10" → OpenBound(min=10)."""

    min: int = Field(ge=0)


NumberValue = int | OpenBound
