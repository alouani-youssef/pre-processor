import pytest

from app.inference.reference import (
    InvalidModelReferenceError,
    format_reference,
    normalize_reference,
    parse_reference,
)

UC = "reservation_management"


@pytest.mark.parametrize(
    ("reference", "normalized", "parsed"),
    [
        (UC, f"{UC}:latest", (UC, None)),
        (f"{UC}:latest", f"{UC}:latest", (UC, None)),
        (f"{UC}:v1.0.0", f"{UC}:v1.0.0", (UC, "v1.0.0")),
    ],
)
def test_normalize_and_parse(
    reference: str, normalized: str, parsed: tuple[str, str | None]
) -> None:
    assert normalize_reference(reference) == normalized
    assert parse_reference(reference) == parsed


@pytest.mark.parametrize("bad", ["", ":v1", "name:", "a:b:c", "../x", "name:-v1"])
def test_invalid_references(bad: str) -> None:
    with pytest.raises(InvalidModelReferenceError):
        normalize_reference(bad)


def test_format_reference() -> None:
    assert format_reference("complaint", "v2") == "complaint:v2"
