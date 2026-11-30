from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
FASTTEXT_MODEL = REPO_ROOT / "models" / "lid.176.ftz"


@pytest.fixture(scope="session")
def fasttext_model_path() -> Path:
    """The FastText model, resolved from the repo root so pytest works from any directory."""
    if not FASTTEXT_MODEL.is_file():
        pytest.fail(f"{FASTTEXT_MODEL} is missing: run the model download step in README.md")
    return FASTTEXT_MODEL
