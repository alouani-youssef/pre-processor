import importlib
import sys

import pytest


def test_python_is_312() -> None:
    assert sys.version_info[:2] == (3, 12)


@pytest.mark.parametrize(
    "module",
    [
        "fastapi",
        "pydantic",
        "pydantic_settings",
        "sqlalchemy",
        "psycopg",
        "alembic",
        "httpx",
        "fasttext",
        "spacy",
        "sklearn",
        "numpy",
        "scipy",
        "joblib",
        "rapidfuzz",
        "yaml",
        "phonenumbers",
        "app",
        "settings",
        "torch",
        "sentence_transformers",
    ],
)
def test_dependency_importable(module: str) -> None:
    importlib.import_module(module)
