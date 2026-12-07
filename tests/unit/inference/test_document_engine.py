import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from doc_fixtures import FakeEncoder, RecordingEncoder, dataset, use_case

from app.artifacts import artifact_version_dir
from app.core.contracts import InferenceRequest, SlotStatus, UseCase
from app.documents.training import train_language
from app.inference import document
from app.inference.document import DocumentEngine, UnknownInputFieldError

RED_SMALL = "item 7\ncherry tomato ruby crimson\ntiny little mini"


def _train(tmp_path: Path, uc: UseCase, train: Any = None) -> Path:
    out = artifact_version_dir(tmp_path / "artifacts", uc.name, "v1") / "classifiers" / "en"
    metrics = train_language(
        train or dataset(), dataset(12, start=100), uc, tmp_path, FakeEncoder(), out
    )
    (out / "metrics.json").write_text(json.dumps(metrics))
    return tmp_path / "artifacts"


def _engine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, train: Any = None, encoder: Any = None
) -> DocumentEngine:
    uc = use_case()
    artifacts = _train(tmp_path, uc, train)
    monkeypatch.setattr(document, "SentenceEncoder", lambda path: encoder or FakeEncoder())
    return DocumentEngine.from_artifacts(
        uc, artifacts, version="v1", languages=["en"], encoders={"en": tmp_path / "enc"}
    )


def _request(text: str = RED_SMALL, **over: Any) -> InferenceRequest:
    data: dict[str, Any] = {
        "text": text,
        "language": "en",
        "reference_time": datetime(2026, 12, 4, tzinfo=UTC),
        "timezone": "Africa/Casablanca",
    }
    return InferenceRequest(**(data | over))


def _same_text() -> Any:
    ds = dataset()
    return ds.model_copy(
        update={"examples": [e.model_copy(update={"text": "same"}) for e in ds.examples]}
    )


def test_parse_returns_labels_and_label_slots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = _engine(tmp_path, monkeypatch).parse(_request())
    assert response.intent is not None and response.intent.name == "doc.item"
    assert response.intent.confidence == 1.0
    labels = {lb.name: lb.value for lb in response.labels}
    assert labels["color"] == "red"
    color = response.slots["color"]
    assert (color.status, color.source, color.value, color.type) == (
        SlotStatus.FILLED, "label", "red", "label"
    )
    assert response.metadata.use_case == "doc_case"
    assert response.metadata.model_version == "v1"


def test_abstained_label_uses_unstated_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = _engine(tmp_path, monkeypatch, train=_same_text()).parse(_request())
    size = response.slots["size"]
    assert (size.status, size.source, size.value) == (SlotStatus.FILLED, "default", "unstated")


def test_abstained_label_without_unstated_is_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = _engine(tmp_path, monkeypatch, train=_same_text()).parse(_request())
    assert response.slots["color"].status == SlotStatus.EMPTY
    assert response.slots["color"].reason == "below the precision threshold"
    assert "color" not in {lb.name for lb in response.labels}


def test_entity_slots_empty_with_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    thing = _engine(tmp_path, monkeypatch).parse(_request()).slots["thing"]
    assert thing.status == SlotStatus.EMPTY
    assert thing.reason == "entity extraction is not trained for document use cases yet"


def test_untrained_language_returns_empty_response(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    response = _engine(tmp_path, monkeypatch).parse(_request(language="fr"))
    assert response.intent is None
    assert response.labels == [] and response.slots == {}


def test_unknown_input_field_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(UnknownInputFieldError, match="unknown input field: nope"):
        _engine(tmp_path, monkeypatch).parse(_request(fields={"nope": "x"}))


def test_long_document_is_embedded_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    enc = RecordingEncoder()
    engine = _engine(tmp_path, monkeypatch, encoder=enc)
    enc.texts.clear()
    engine.parse(_request())
    assert len(enc.texts) == len(set(enc.texts))


def test_store_loads_document_engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.inference.store import ModelRef, make_loader
    from settings import Settings

    uc = use_case()
    artifacts = _train(tmp_path, uc)
    monkeypatch.setattr(document, "SentenceEncoder", lambda path: FakeEncoder())
    settings = Settings(artifacts_dir=artifacts, encoders={"en": tmp_path / "enc"})
    ref = ModelRef(
        use_case=uc, version="v1", source="artifacts", path=artifacts, languages=("en",)
    )
    assert isinstance(make_loader(settings, client=None)(ref), DocumentEngine)


def test_parse_endpoint_maps_unknown_field_to_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient

    from app.core.contracts.language import LanguageDetection
    from app.inference.store import ModelStore
    from app.server import create_app

    class Detector:
        def detect(self, text: str) -> LanguageDetection:
            return LanguageDetection(
                status="detected", language="en", confidence=0.99, candidates=[]
            )

    engine = _engine(tmp_path, monkeypatch)
    app = create_app()
    store = ModelStore(max_loaded=4)
    store.register(engine, activate=True)
    app.state.model_store = store
    app.state.language_detector = Detector()
    client = TestClient(app)
    body = {"text": RED_SMALL, "reference_time": "2026-12-04T08:00:00Z", "timezone": "UTC"}
    ok = client.post("/v1/parse?model=doc_case", json=body)
    assert ok.status_code == 200
    assert {lb["name"] for lb in ok.json()["labels"]} >= {"color"}
    bad = client.post("/v1/parse?model=doc_case", json=body | {"fields": {"nope": "x"}})
    assert bad.status_code == 422
    assert bad.json()["detail"] == "unknown input field: nope"
