"""The real FastText and spaCy models, loaded by the app's own lifespan."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.server import create_app
from settings import get_settings


@pytest.fixture(scope="module")
def app_client(fasttext_model_path: Path) -> Iterator[TestClient]:
    mp = pytest.MonkeyPatch()
    mp.setenv("FASTTEXT_MODEL_PATH", str(fasttext_model_path))
    get_settings.cache_clear()
    try:
        with TestClient(create_app()) as client:
            yield client
    finally:
        mp.undo()
        get_settings.cache_clear()


def test_process_english_in_original_offsets(app_client: TestClient) -> None:
    text = "Hi  there, I would like to book a table for 4 people"
    body = app_client.post("/v1/process", json={"text": text}).json()
    assert body["detection"]["status"] == "detected"
    assert body["detection"]["language"] == "en"
    assert body["normalized"]["text"].startswith("Hi there,")
    there = next(t for t in body["tokens"] if t["text"] == "there")
    assert (there["start"], there["end"]) == (4, 9)
    assert text[there["start"] : there["end"]] == "there"


def test_tokenize_french(app_client: TestClient) -> None:
    text = "Je voudrais réserver une table pour demain soir"
    body = app_client.post("/v1/tokenize", json={"text": text}).json()
    assert body["detection"]["language"] == "fr"
    assert [t["text"] for t in body["tokens"]][:3] == ["Je", "voudrais", "réserver"]


def test_reference_only_is_uncertain_without_tokens(app_client: TestClient) -> None:
    body = app_client.post("/v1/tokenize", json={"text": "REF-33291"}).json()
    assert body["detection"]["status"] == "uncertain"
    assert body["tokens"] is None


def test_spanish_is_unsupported(app_client: TestClient) -> None:
    text = "Quisiera reservar una mesa para cuatro personas"
    body = app_client.post("/v1/detect", json={"text": text}).json()
    assert body["status"] == "unsupported"
    assert body["language"] is None
