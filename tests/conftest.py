from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.core.contracts import LanguageCode, ProcessingContext

REPO_ROOT = Path(__file__).resolve().parents[1]
FASTTEXT_MODEL = REPO_ROOT / "models" / "lid.176.ftz"


@pytest.fixture(scope="session")
def fasttext_model_path() -> Path:
    """The FastText model, resolved from the repo root so pytest works from any directory."""
    if not FASTTEXT_MODEL.is_file():
        pytest.fail(f"{FASTTEXT_MODEL} is missing: run the model download step in README.md")
    return FASTTEXT_MODEL


def _ctx(language: LanguageCode) -> ProcessingContext:
    return ProcessingContext(
        language=language,
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
        locale="en_US" if language == "en" else "fr_FR",
    )


@pytest.fixture
def en() -> ProcessingContext:
    """English processing context; reference time 2026-11-30T08:00Z, Africa/Casablanca."""
    return _ctx("en")


@pytest.fixture
def fr() -> ProcessingContext:
    """French processing context; reference time 2026-11-30T08:00Z, Africa/Casablanca."""
    return _ctx("fr")
