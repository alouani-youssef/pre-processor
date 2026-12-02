from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.classification.intent import IntentClassifier
from app.classification.model import TextClassifier
from app.core.contracts import (
    DetectedLanguage,
    Entity,
    InferenceOptions,
    InferenceRequest,
    LanguageDetection,
    ProcessingContext,
    SlotStatus,
)
from app.inference.engine import InferenceEngine, LanguageModels
from app.inference.store import ModelStore
from app.server import create_app
from app.slots.tagger import TaggedSpan
from app.use_cases.loader import load_use_case


class _FakeDetector:
    def __init__(self, result: LanguageDetection) -> None:
        self._result = result

    def detect(self, text: str) -> LanguageDetection:
        return self._result


class _FakeTagger:
    def __init__(self, spans: list[TaggedSpan]) -> None:
        self._spans = spans

    def tag(
        self, text: str, entities: list[Entity], allowed: set[str] | None = None
    ) -> list[TaggedSpan]:
        return [s for s in self._spans if allowed is None or s.slot in allowed]


def _make_engine(
    version: str = "1.0.0",
    spans: list[TaggedSpan] | None = None,
    use_case_name: str | None = None,
) -> InferenceEngine:
    use_case = load_use_case(Path("uses_cases/reservation_management/def.yaml"))
    if use_case_name is not None:
        use_case = use_case.model_copy(update={"name": use_case_name})
    clf = TextClassifier().fit(
        [
            "Book a table for 4 people",
            "Cancel my reservation",
            "Great food 5/5",
            "What is your pet policy",
        ],
        ["reservation.create", "reservation.cancel", "feedback.submit", "policy.inquiry"],
    )
    policy_clf = TextClassifier().fit(["pet policy", "parking"], ["pets", "parking"])
    rating_clf = TextClassifier().fit(["terrible", "amazing"], ["1", "5"])

    def fake_extract(text: str, ctx: ProcessingContext) -> list[Entity]:
        if "4" in text:
            idx = text.index("4")
            return [
                Entity(
                    type="number", raw="4", value=4, start=idx, end=idx + 1, extractor="duckling"
                )
            ]
        return []

    lang_models = LanguageModels(
        intent_classifier=IntentClassifier(clf, threshold=0.20),
        policy_classifier=policy_clf,
        rating_classifier=rating_clf,
        slot_tagger=_FakeTagger(spans or []),  # type: ignore[arg-type]
    )
    return InferenceEngine(
        version=version,
        use_case=use_case,
        models={"en": lang_models},
        extract_fn=fake_extract,
    )


def test_engine_early_exit_on_unsupported_language() -> None:
    engine = _make_engine()
    req = InferenceRequest(
        text="hola mundo",
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
    )
    resp = engine.parse(
        req,
        detector=_FakeDetector(
            LanguageDetection(
                status="unsupported",
                candidates=[DetectedLanguage(code="es", confidence=0.9)],
            )
        ),
    )
    assert resp.language.code == "unsupported"
    assert resp.intent is None
    assert resp.slots == {}
    assert resp.metadata.model_version == "1.0.0"


def test_engine_full_parse_and_options() -> None:
    text = "Book a table for 4 people"
    idx = text.index("4")
    engine = _make_engine(
        spans=[TaggedSpan(slot="party_size", start=idx, end=idx + 1, text="4", score=0.95)]
    )
    req = InferenceRequest(
        text=text,
        language="en",
        reference_time=datetime(2026, 11, 30, 8, 0, tzinfo=UTC),
        timezone="Africa/Casablanca",
        options=InferenceOptions(include_entities=False, include_intents=False, include_slots=True),
    )
    resp = engine.parse(req)
    assert resp.language.code == "en"
    assert resp.intent is not None and resp.intent.name == "reservation.create"
    assert resp.intents == []
    assert resp.entities == []
    assert resp.slots["party_size"].status == SlotStatus.FILLED
    assert resp.slots["party_size"].value == 4


def test_http_parse_and_models_endpoints(tmp_path: Path) -> None:
    app = create_app()
    store = ModelStore()
    store.register(_make_engine("1.0.0"), activate=True)
    store.register(_make_engine("2.0.0"), activate=False)
    store.register(_make_engine("0.1.0", use_case_name="complaint"), activate=True)
    store.set_use_case("empty", {}, None)
    app.state.model_store = store
    app.state.language_detector = _FakeDetector(
        LanguageDetection(status="detected", language="en", confidence=0.99)
    )
    client = TestClient(app)

    models_resp = client.get("/v1/models")
    assert models_resp.status_code == 200
    assert models_resp.json() == {
        "models": [
            {
                "model": "complaint:0.1.0",
                "use_case": "complaint",
                "version": "0.1.0",
                "active": True,
                "loaded": True,
            },
            {
                "model": "reservation_management:1.0.0",
                "use_case": "reservation_management",
                "version": "1.0.0",
                "active": True,
                "loaded": True,
            },
            {
                "model": "reservation_management:2.0.0",
                "use_case": "reservation_management",
                "version": "2.0.0",
                "active": False,
                "loaded": True,
            },
        ]
    }

    payload = {
        "text": "Book a table for 4 people",
        "reference_time": "2026-11-30T08:00:00Z",
        "timezone": "Africa/Casablanca",
    }
    base = "/v1/parse?model=reservation_management"
    r1 = client.post(base, json=payload)
    assert r1.status_code == 200
    assert r1.json()["metadata"]["model_version"] == "1.0.0"
    assert r1.json()["metadata"]["use_case"] == "reservation_management"
    assert r1.json()["metadata"]["model"] == "reservation_management:1.0.0"

    latest = client.post("/v1/parse?model=reservation_management:latest", json=payload)
    assert latest.status_code == 200
    assert latest.json()["metadata"]["model"] == "reservation_management:1.0.0"

    r2 = client.post(f"{base}:2.0.0", json=payload)
    assert r2.status_code == 200
    assert r2.json()["metadata"]["model_version"] == "2.0.0"

    other = client.post("/v1/parse?model=complaint", json=payload)
    assert other.status_code == 200
    assert other.json()["metadata"] == {
        **other.json()["metadata"],
        "use_case": "complaint",
        "model_version": "0.1.0",
    }

    assert client.post(f"{base}:9.9.9", json=payload).status_code == 404
    assert client.post("/v1/parse?model=unknown", json=payload).status_code == 404
    assert client.post("/v1/parse?model=unknown:1.0.0", json=payload).status_code == 404
    assert client.post("/v1/parse?model=empty", json=payload).status_code == 503
    assert client.post("/v1/parse", json=payload).status_code == 422  # model is required
    for bad in ("", ":1.0.0", "reservation_management:", "a:b:c", "../x"):
        assert client.post("/v1/parse", params={"model": bad}, json=payload).status_code == 422
    # the language is always detected; it cannot be supplied
    assert client.post(base, json={**payload, "language": "en"}).status_code == 422
    app.state.language_detector = None
    unavailable = client.post(base, json=payload)
    assert unavailable.status_code == 503
    assert unavailable.json() == {"detail": "language model unavailable"}
    assert client.post(base, json={**payload, "model_version": "1.0.0"}).status_code == 422
