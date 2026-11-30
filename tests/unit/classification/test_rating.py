import pytest

from app.classification.rating import explicit_rating, to_five


@pytest.mark.parametrize(
    ("value", "scale", "five"),
    [
        (4, 5, "4"),
        (9, 10, "5"),
        (2.5, 5, "3"),
        (3.5, 5, "4"),
        (4.8, 5, "5"),
        (1, 10, "1"),
        (0, 5, "1"),
    ],
)
def test_to_five(value: float, scale: int, five: str) -> None:
    assert to_five(value, scale) == five


def test_explicit_rating_from_text() -> None:
    assert explicit_rating("Food was great. I'd give it 2 stars.", "en") == "2"
    assert explicit_rating("Super dîner, 9/10 !", "fr") == "5"
    assert explicit_rating("Lovely evening, thank you", "en") is None
