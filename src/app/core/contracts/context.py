from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, field_validator

from ._base import FrozenModel
from .language import LanguageCode


def validate_timezone(value: str) -> str:
    """Return `value` if it is a known IANA timezone, else raise ValueError."""
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown timezone: {value!r}") from exc
    return value


class ProcessingContext(FrozenModel):
    """Everything an engine needs besides the text; there is no implicit clock."""

    language: LanguageCode
    reference_time: AwareDatetime
    timezone: str
    locale: str

    _check_timezone = field_validator("timezone")(validate_timezone)
