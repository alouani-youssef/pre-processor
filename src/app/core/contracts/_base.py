from pydantic import BaseModel, ConfigDict


class FrozenModel(BaseModel):
    """Immutable contract base: unknown fields are rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")
