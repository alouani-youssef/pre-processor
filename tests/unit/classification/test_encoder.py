from pathlib import Path

import numpy as np
import pytest
from fake_encoder import FakeEncoder

from app.classification.encoder import (
    DEFAULT_ENCODER_DIR,
    SETFIT_MAX_SEQ_LENGTH,
    CachedEncoder,
    EncoderClassifier,
    SentenceEncoder,
    contrastive_pairs,
)

CLOUD = ["aws lambda kubernetes", "terraform aws cloud", "kubernetes helm cloud", "aws s3 iam"]
FRONT = ["react css html", "vue typescript css", "react hooks html", "angular css dom"]


def _fit() -> EncoderClassifier:
    texts = CLOUD + FRONT + CLOUD[:2] + FRONT[:2]
    labels = ["cloud"] * 4 + ["front"] * 4 + ["cloud"] * 2 + ["front"] * 2
    return EncoderClassifier(CachedEncoder(FakeEncoder())).fit(texts, labels)


def test_fit_and_predict_with_fake_encoder() -> None:
    clf = _fit()
    assert clf.labels == ["cloud", "front"]
    assert clf.predict_proba("aws kubernetes")[0][0] == "cloud"
    assert clf.predict_proba("react html")[0][0] == "front"


def test_single_label_raises() -> None:
    with pytest.raises(ValueError):
        EncoderClassifier(FakeEncoder()).fit(["a", "b"], ["x", "x"])


def test_empty_text_is_classified() -> None:
    probs = _fit().predict_proba("")
    assert {label for label, _ in probs} == {"cloud", "front"}
    assert abs(sum(p for _, p in probs) - 1.0) < 1e-9


def test_save_load_round_trip(tmp_path: Path) -> None:
    clf = _fit()
    clf.save(tmp_path / "role.joblib")
    loaded = EncoderClassifier.load(tmp_path / "role.joblib", FakeEncoder())
    for text in ("aws helm", "css dom", ""):
        a = dict(clf.predict_proba(text))
        b = dict(loaded.predict_proba(text))
        assert all(abs(a[k] - b[k]) < 1e-6 for k in a)


def test_load_rejects_other_encoder(tmp_path: Path) -> None:
    _fit().save(tmp_path / "role.joblib")
    with pytest.raises(ValueError, match="encoder"):
        EncoderClassifier.load(tmp_path / "role.joblib", FakeEncoder(name="other@1"))


def test_cache_memoizes_per_instance() -> None:
    inner = FakeEncoder()
    cached = CachedEncoder(inner)
    first = cached.encode(["a b", "c", "a b"])
    again = cached.encode(["c", "a b"])
    assert inner.calls == 1
    assert np.allclose(first[0], again[1]) and np.allclose(first[1], again[0])
    other = CachedEncoder(inner)
    other.encode(["a b"])
    assert inner.calls == 2
    assert cached.name == inner.name


def test_missing_model_dir_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="download"):
        SentenceEncoder(tmp_path / "missing")


@pytest.mark.integration
def test_real_model_smoke() -> None:
    if not DEFAULT_ENCODER_DIR.is_dir():
        pytest.skip("encoder not downloaded")
    vectors = SentenceEncoder(DEFAULT_ENCODER_DIR).encode(["Python developer", "React engineer"])
    assert vectors.shape == (2, 384)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1.0, atol=1e-4)


def test_hybrid_mode_fits_and_round_trips(tmp_path: Path) -> None:
    texts = CLOUD + FRONT + CLOUD[:2] + FRONT[:2]
    labels = ["cloud"] * 4 + ["front"] * 4 + ["cloud"] * 2 + ["front"] * 2
    clf = EncoderClassifier(FakeEncoder(), mode="hybrid", C=10.0).fit(texts, labels)
    assert clf.predict_proba("react css")[0][0] == "front"
    clf.save(tmp_path / "seg.joblib")
    loaded = EncoderClassifier.load(tmp_path / "seg.joblib", FakeEncoder())
    assert loaded.mode == "hybrid"
    a, b = dict(clf.predict_proba("aws helm")), dict(loaded.predict_proba("aws helm"))
    assert all(abs(a[k] - b[k]) < 1e-6 for k in a)


def test_c_reaches_the_head() -> None:
    texts = CLOUD + FRONT
    labels = ["cloud"] * 4 + ["front"] * 4
    soft = EncoderClassifier(FakeEncoder(), C=0.01).fit(texts, labels)
    sharp = EncoderClassifier(FakeEncoder(), C=100.0).fit(texts, labels)
    assert sharp.predict_proba("aws lambda")[0][1] > soft.predict_proba("aws lambda")[0][1]


def test_setfit_requires_sentence_encoder() -> None:
    with pytest.raises(TypeError, match="SentenceEncoder"):
        EncoderClassifier(FakeEncoder(), mode="setfit").fit(CLOUD + FRONT, ["c"] * 4 + ["f"] * 4)


def test_contrastive_pairs() -> None:
    texts = CLOUD + FRONT
    labels = ["cloud"] * 4 + ["front"] * 4
    side = dict(zip(texts, labels, strict=True))
    a, b, scores = contrastive_pairs(texts, labels, iterations=2, max_pairs=1000, seed=0)
    assert len(a) == len(b) == len(scores) == 2 * 2 * len(texts)
    assert scores.count(1.0) == scores.count(0.0)
    for x, y, s in zip(a, b, scores, strict=True):
        assert (side[x] == side[y]) == (s == 1.0)
    assert contrastive_pairs(texts, labels, 2, 1000, seed=0) == (a, b, scores)  # deterministic
    capped = contrastive_pairs(texts, labels, iterations=5, max_pairs=7, seed=0)
    assert len(capped[0]) == 7


def test_contrastive_pairs_singleton_label() -> None:
    a, b, scores = contrastive_pairs(["x y", "p q", "r s"], ["solo", "duo", "duo"], 1, 100, 0)
    assert ("x y", "x y", 1.0) in zip(a, b, scores, strict=True)  # its own positive


@pytest.mark.integration
def test_setfit_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if not DEFAULT_ENCODER_DIR.is_dir():
        pytest.skip("encoder not downloaded")
    clf = EncoderClassifier(SentenceEncoder(DEFAULT_ENCODER_DIR.resolve()), mode="setfit")
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    clf.fit(CLOUD + FRONT, ["cloud"] * 4 + ["front"] * 4)
    assert list(work.iterdir()) == []  # no trainer checkpoints left in the working directory
    monkeypatch.undo()
    body = clf._tuned
    assert body.device.type == "cpu"  # MPS thrashes across repeated fine-tunes
    assert body.max_seq_length == SETFIT_MAX_SEQ_LENGTH
    assert clf.predict_proba("aws terraform")[0][0] == "cloud"
    clf.save(tmp_path / "role.joblib")
    loaded = EncoderClassifier.load(tmp_path / "role.joblib", SentenceEncoder(DEFAULT_ENCODER_DIR))
    a, b = dict(clf.predict_proba("vue css")), dict(loaded.predict_proba("vue css"))
    assert all(abs(a[k] - b[k]) < 1e-4 for k in a)


def test_encoder_for_missing_folder(tmp_path: Path) -> None:
    from app.classification.encoder import encoder_for
    from settings import Settings

    settings = Settings(_env_file=None, encoders={"fr": tmp_path / "missing"})  # type: ignore[call-arg]
    with pytest.raises(FileNotFoundError, match="download --model-id"):
        encoder_for(settings, "fr")


def test_sentence_encoder_prefix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import sentence_transformers

    seen: list[list[str]] = []

    class Stub:
        max_seq_length = 0

        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        def encode(self, texts: list[str], **kwargs: object) -> np.ndarray:
            seen.append(list(texts))
            return np.ones((len(texts), 4))

    monkeypatch.setattr(sentence_transformers, "SentenceTransformer", Stub)
    (tmp_path / "config.json").write_text("{}")
    (tmp_path / "PREFIX").write_text("query: ")
    SentenceEncoder(tmp_path).encode(["x"])
    assert seen == [["query: x"]]


def test_pooled_encoder_means_chunks_of_long_texts() -> None:
    from app.classification.encoder import PooledEncoder

    base = FakeEncoder()
    pooled = PooledEncoder(base, max_words=3)
    long_text = "aws lambda kubernetes\nreact css html"
    expected = base.encode(["aws lambda kubernetes", "react css html"]).mean(axis=0)
    expected /= np.linalg.norm(expected)
    assert np.allclose(pooled.encode([long_text])[0], expected)
    assert np.allclose(pooled.encode(["aws s3"])[0], base.encode(["aws s3"])[0])
    assert pooled.name == "fake@0+pool3"


def test_pooled_encoder_splits_long_lines() -> None:
    from app.classification.encoder import chunks

    assert chunks("a b c d e", 2) == ["a b", "c d", "e"]
    assert chunks("a b\nc\n\nd e f", 3) == ["a b\nc", "d e f"]
