from pathlib import Path

from doc_fixtures import FakeEncoder, dataset, use_case

from app.classification.encoder import CachedEncoder, EncoderClassifier
from app.core.contracts import LabelInput
from app.documents.labels import DocumentLabelModel, label_input_text, label_sets
from app.documents.rules import KeywordRule, KeywordRules


def _fitted(encoder: FakeEncoder) -> EncoderClassifier:
    texts, values = label_sets(dataset(), use_case())["color"]
    return EncoderClassifier(CachedEncoder(encoder)).fit(texts, values)


def test_label_input_text_joins_fields_in_order() -> None:
    li = LabelInput(fields=["title", "text"])
    assert label_input_text({"text": "body", "title": "Head"}, li) == "Head\nbody"
    assert label_input_text({"text": "body", "title": None}, li) == "body"


def test_label_sets_reads_doc_labels() -> None:
    sets = label_sets(dataset(6), use_case())
    assert sets["color"][1] == ["red", "blue", "red", "blue", "red", "blue"]
    assert sets["size"][1][:3] == ["small", "large", "unstated"]
    assert sets["color"][0][0].startswith("item 0\n")


def test_label_sets_applies_to() -> None:
    uc = use_case(
        intents=[{"name": "doc.item"}, {"name": "other.item"}],
        labels=[
            {"name": "color", "allowed_values": ["red", "blue"], "applies_to": ["other.item"]},
        ],
        slots={},
    )
    assert label_sets(dataset(6), uc)["color"] == ([], [])


def test_predict_abstains_to_unstated() -> None:
    enc = FakeEncoder()
    model = DocumentLabelModel("size", _fitted(enc), None, None, "unstated")
    assert model.predict("cherry") == ("unstated", None, "default")
    assert DocumentLabelModel("color", _fitted(enc), None, None, None).predict("cherry") is None


def test_predict_classifier_at_threshold() -> None:
    model = DocumentLabelModel("color", _fitted(FakeEncoder()), 0.2, None, None)
    value, confidence, source = model.predict("cherry tomato ruby crimson")  # type: ignore[misc]
    assert (value, source) == ("red", "classifier")
    assert confidence is not None and confidence >= 0.2


def test_predict_rules_win() -> None:
    rules = KeywordRules([KeywordRule(pattern=r"\bcherry\b", value="blue")])
    rules.fit(["cherry", "cherry pie"], ["blue", "blue"])
    model = DocumentLabelModel("color", _fitted(FakeEncoder()), 0.2, rules, None)
    assert model.predict("cherry tomato ruby crimson") == ("blue", None, "rules")


def test_save_load_roundtrip(tmp_path: Path) -> None:
    enc = FakeEncoder()
    model = DocumentLabelModel("color", _fitted(enc), 0.3, None, None)
    model.save(tmp_path / "color.joblib")
    loaded = DocumentLabelModel.load(tmp_path / "color.joblib", enc)
    text = "ocean sky sapphire navy"
    assert loaded.predict(text) == model.predict(text)
    assert (loaded.name, loaded.threshold, loaded.unstated) == ("color", 0.3, None)


def test_label_sets_prefers_normalized_value() -> None:
    from app.documents.dataset import DocLabel

    ds = dataset(2)
    first = ds.examples[0].model_copy(
        update={"entities": [DocLabel(type="color", value="Cherry red", normalized="red")]}
    )
    ds = ds.model_copy(update={"examples": [first, *ds.examples[1:]]})
    assert label_sets(ds, use_case())["color"][1] == ["red", "blue"]
