from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.contracts import (
    DetectedLanguage,
    LanguageCode,
    LanguageDetection,
    ProcessedText,
    Token,
)
from app.language.processing import normalize
from app.server import create_app
from settings import Settings

DETECTED = LanguageDetection(
    status="detected",
    language="en",
    confidence=0.97,
    candidates=[DetectedLanguage(code="en", confidence=0.9)],
)
UNSUPPORTED = LanguageDetection(
    status="unsupported", candidates=[DetectedLanguage(code="es", confidence=0.8)]
)
UNCERTAIN = LanguageDetection(status="uncertain")
TOKEN = Token(
    text="Book",
    lower="book",
    start=0,
    end=4,
    norm_start=0,
    norm_end=4,
    shape="Xxxx",
    prefix="Boo",
    suffix="ook",
    is_alpha=True,
    is_digit=False,
    is_punct=False,
    like_num=False,
    has_vector=True,
)
TOKEN_JSON = TOKEN.model_dump(mode="json")


class FakeDetector:
    def __init__(self, result: LanguageDetection) -> None:
        self.result = result

    def detect(self, text: str) -> LanguageDetection:
        return self.result


class FakeProcessor:
    """Normalizes for real; returns one fixed token so the token schema mapping is exercised."""

    def __init__(self) -> None:
        self.calls: list[LanguageCode] = []

    def process(self, text: str, language: LanguageCode) -> ProcessedText:
        self.calls.append(language)
        return ProcessedText(
            language=language, original=text, normalized=normalize(text), tokens=[TOKEN]
        )


@pytest.fixture
def processor() -> FakeProcessor:
    return FakeProcessor()


def client(detection: LanguageDetection | None, processor: FakeProcessor | None) -> TestClient:
    app = create_app()
    app.state.language_detector = FakeDetector(detection) if detection else None
    app.state.text_processor = processor
    return TestClient(app)


@pytest.fixture
def detected(processor: FakeProcessor) -> Iterator[TestClient]:
    yield client(DETECTED, processor)


def test_detect_detected(detected: TestClient) -> None:
    response = detected.post("/v1/detect", json={"text": "Book a table"})
    assert response.status_code == 200
    assert response.json() == {
        "status": "detected",
        "language": "en",
        "confidence": 0.97,
        "candidates": [{"code": "en", "confidence": 0.9}],
    }


@pytest.mark.parametrize("result", [UNSUPPORTED, UNCERTAIN])
def test_detect_unsupported_and_uncertain_are_answers(result: LanguageDetection) -> None:
    response = client(result, None).post("/v1/detect", json={"text": "hola"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == result.status and body["language"] is None


@pytest.mark.parametrize(
    "payload",
    [{}, {"text": ""}, {"text": 3}, {"text": "a" * 10_001}],
    ids=["missing", "empty", "not-a-string", "too-long"],
)
@pytest.mark.parametrize("path", ["/v1/detect", "/v1/normalize", "/v1/tokenize", "/v1/process"])
def test_invalid_text_is_422(detected: TestClient, path: str, payload: dict[str, object]) -> None:
    assert detected.post(path, json=payload).status_code == 422


@pytest.mark.parametrize("path", ["/v1/detect", "/v1/tokenize", "/v1/process"])
def test_missing_detector_is_503(processor: FakeProcessor, path: str) -> None:
    response = client(None, processor).post(path, json={"text": "Book a table"})
    assert response.status_code == 503
    assert response.json() == {"detail": "language model unavailable"}


@pytest.mark.parametrize("path", ["/v1/tokenize", "/v1/process"])
def test_missing_processor_is_503(path: str) -> None:
    response = client(DETECTED, None).post(path, json={"text": "Book a table"})
    assert response.status_code == 503
    assert response.json() == {"detail": "tokenizer unavailable"}


def test_normalize_needs_no_model() -> None:
    response = client(None, None).post("/v1/normalize", json={"text": "  Hi   “you”!!! "})
    assert response.status_code == 200
    body = response.json()
    assert body["original"] == "  Hi   “you”!!! "
    assert body["text"] == 'Hi "you"!'
    assert body["lowered"] == 'hi "you"!'
    assert body["spans"][0] == [2, 3]
    assert body["spans"][-1] == [12, 15]


def test_tokenize_detected(detected: TestClient, processor: FakeProcessor) -> None:
    response = detected.post("/v1/tokenize", json={"text": "Book a table"})
    assert response.status_code == 200
    body = response.json()
    assert body["detection"]["language"] == "en"
    assert body["tokens"] == [TOKEN_JSON]
    assert processor.calls == ["en"]


@pytest.mark.parametrize("result", [UNSUPPORTED, UNCERTAIN])
@pytest.mark.parametrize("path", ["/v1/tokenize", "/v1/process"])
def test_no_tokens_without_detected_language(
    processor: FakeProcessor, result: LanguageDetection, path: str
) -> None:
    response = client(result, processor).post(path, json={"text": "hola amigos"})
    assert response.status_code == 200
    body = response.json()
    assert body["detection"]["status"] == result.status
    assert body["tokens"] is None
    assert processor.calls == []  # never tokenized with a guessed language


def test_process_returns_normalized_even_when_uncertain(processor: FakeProcessor) -> None:
    body = client(UNCERTAIN, processor).post("/v1/process", json={"text": "REF-1  42"}).json()
    assert body["normalized"]["text"] == "REF-1 42"


def test_process_detected(detected: TestClient) -> None:
    body = detected.post("/v1/process", json={"text": "Book  a table"}).json()
    assert body["detection"]["status"] == "detected"
    assert body["normalized"]["text"] == "Book a table"
    assert body["tokens"] == [TOKEN_JSON]


def test_languages() -> None:
    response = client(None, None).get("/v1/languages")
    assert response.status_code == 200
    languages = {lang["code"]: lang["capabilities"] for lang in response.json()["languages"]}
    assert languages == {
        "en": ["detection", "normalization", "tokenization"],
        "fr": ["detection", "normalization", "tokenization"],
    }


def test_metrics_reads_disk_without_store(monkeypatch: pytest.MonkeyPatch) -> None:
    repo = Path(__file__).resolve().parents[3]
    settings = Settings(use_cases_dir=repo / "uses_cases", artifacts_dir=repo / "artifacts")
    monkeypatch.setattr("app.api.v1.get_settings", lambda: settings)
    app = create_app()
    app.state.model_store = None
    http = TestClient(app)
    r = http.get("/v1/metrics", params={"model": "reservation_management:v1.0.0"})
    assert r.status_code == 200
    assert "en" in r.json()["evaluation"]["languages"]
    assert http.get("/v1/metrics", params={"model": "reservation_management"}).status_code == 503


def test_parse_accepts_long_documents_and_fields() -> None:
    from app.api.schemas import ParseRequest

    body = ParseRequest(
        text="word " * 5000,  # 25,000 characters: a long job posting
        reference_time="2026-12-04T08:00:00Z",  # type: ignore[arg-type]
        timezone="UTC",
        fields={"title": "Engineer"},
    )
    assert body.to_contract().fields == {"title": "Engineer"}
