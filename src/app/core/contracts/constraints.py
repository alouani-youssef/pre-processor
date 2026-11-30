"""Per-type entity and slot constraints (ARCHITECTURE §4, TECHNICAL_SPECS §4.6).

Each entity type has its own constraint model; unknown keys are configuration errors.
These models only declare constraints. Evaluating them against values starts in Phase 3.
"""

import re
from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import Field, StringConstraints, field_validator, model_validator

from ._base import FrozenModel

EntityType = Literal[
    "person",
    "phone",
    "email",
    "number",
    "date",
    "time",
    "reference",
    "text",
    "status",
    "rating",
]

ReferenceDate = Literal["reference_date"]
HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]
Region = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
PositiveInt = Annotated[int, Field(ge=1)]

LOWER_BOUNDS = ("min", "min_tokens", "min_length")
UPPER_BOUNDS = ("max", "max_tokens", "max_length", "max_days_ahead")


def _check_order(model: FrozenModel, low: str, high: str) -> None:
    lo, hi = getattr(model, low), getattr(model, high)
    if lo is not None and hi is not None and lo > hi:
        raise ValueError(f"{low} ({lo}) must not exceed {high} ({hi})")


class NumberConstraints(FrozenModel):
    min: float | None = None
    max: float | None = None
    integer: bool | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        _check_order(self, "min", "max")
        return self


class DateConstraints(FrozenModel):
    not_before: date | ReferenceDate | None = None
    not_after: date | ReferenceDate | None = None
    max_days_ahead: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if isinstance(self.not_before, date) and isinstance(self.not_after, date):
            _check_order(self, "not_before", "not_after")
        return self


class TimeConstraints(FrozenModel):
    between: tuple[HHMM, HHMM] | None = None
    step_minutes: int | None = Field(default=None, ge=1, le=60)


class PhoneConstraints(FrozenModel):
    default_region: Region | None = None
    allowed_regions: list[Region] | None = None


class EmailConstraints(FrozenModel):
    pass


class StatusConstraints(FrozenModel):
    """Status values come from the entity's `allowed_values`."""


class ReferenceConstraints(FrozenModel):
    pattern: str | None = None

    @field_validator("pattern")
    @classmethod
    def _compiles(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                re.compile(value)
            except re.error as exc:
                raise ValueError(f"invalid pattern: {exc}") from exc
        return value


class RatingConstraints(FrozenModel):
    scales: list[Annotated[int, Field(ge=2)]] | None = Field(default=None, min_length=1)


class PersonConstraints(FrozenModel):
    min_tokens: PositiveInt | None = None
    max_tokens: PositiveInt | None = None
    max_length: PositiveInt | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        _check_order(self, "min_tokens", "max_tokens")
        return self


class TextConstraints(FrozenModel):
    min_length: PositiveInt | None = None
    max_length: PositiveInt | None = None

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        _check_order(self, "min_length", "max_length")
        return self


Constraints = (
    NumberConstraints
    | DateConstraints
    | TimeConstraints
    | PhoneConstraints
    | EmailConstraints
    | StatusConstraints
    | ReferenceConstraints
    | RatingConstraints
    | PersonConstraints
    | TextConstraints
)

CONSTRAINT_MODELS: dict[EntityType, type[Constraints]] = {
    "number": NumberConstraints,
    "date": DateConstraints,
    "time": TimeConstraints,
    "phone": PhoneConstraints,
    "email": EmailConstraints,
    "status": StatusConstraints,
    "reference": ReferenceConstraints,
    "rating": RatingConstraints,
    "person": PersonConstraints,
    "text": TextConstraints,
}


def parse_constraints(entity_type: EntityType, raw: Mapping[str, Any]) -> Constraints:
    """Validate `raw` against the constraint model of `entity_type`."""
    model = CONSTRAINT_MODELS[entity_type]
    unknown = sorted(set(raw) - set(model.model_fields))
    if unknown:
        raise ValueError(f"unknown constraint key '{unknown[0]}' for type '{entity_type}'")
    return model.model_validate(dict(raw))


def loosened_keys(entity: Constraints, slot: Constraints) -> list[str]:
    """Bounds the slot sets more loosely than the entity. Only keys both sides set count."""
    loose: list[str] = []
    for key in (*LOWER_BOUNDS, *UPPER_BOUNDS):
        ent, sl = getattr(entity, key, None), getattr(slot, key, None)
        if ent is None or sl is None:
            continue
        if (key in LOWER_BOUNDS and sl < ent) or (key in UPPER_BOUNDS and sl > ent):
            loose.append(key)
    return sorted(loose)
