"""Sentence-encoder text classifier (spec: "The classifier", roadmap J3).

`EncoderClassifier` has the `TextClassifier` surface (`fit`, `predict_proba`, `labels`, `save`,
`load`) and classifies L2-normalized sentence embeddings with a logistic-regression head.
The encoder is injected (`Encoder` protocol), so tests use a fake and never download a model.

    uv run python -m app.classification.encoder download [--to models/encoders/bge-small-en-v1.5]
"""

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal, Protocol

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

DEFAULT_ENCODER_ID = "BAAI/bge-small-en-v1.5"
DEFAULT_ENCODER_DIR = Path("models/encoders/bge-small-en-v1.5")
MAX_SEQ_LENGTH = 512
BATCH_SIZE = 64

Mode = Literal["frozen", "setfit"]


class Encoder(Protocol):
    name: str

    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


def _device() -> str:
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"


class SentenceEncoder:
    """A sentence-transformers model loaded from a local folder (never from the network)."""

    def __init__(self, path: Path) -> None:
        if not (path / "config.json").is_file():
            raise FileNotFoundError(
                f"encoder not found at {path}; run: uv run python -m app.classification.encoder"
                " download"
            )
        from sentence_transformers import SentenceTransformer

        self.path = path
        revision_file = path / "REVISION"
        revision = revision_file.read_text().strip() if revision_file.is_file() else "unknown"
        self.name = f"{path.name}@{revision}"
        self.model = SentenceTransformer(str(path), device=_device(), local_files_only=True)
        self.model.max_seq_length = MAX_SEQ_LENGTH

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        vectors = self.model.encode(
            list(texts),
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float64)


class CachedEncoder:
    """Memoizes embeddings by text; one cache per instance (never shared across encoders)."""

    def __init__(self, encoder: Encoder) -> None:
        self.encoder = encoder
        self.name = encoder.name
        self._cache: dict[str, np.ndarray] = {}

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        missing = list(dict.fromkeys(t for t in texts if t not in self._cache))
        if missing:
            for text, vector in zip(missing, self.encoder.encode(missing), strict=True):
                self._cache[text] = vector
        return np.stack([self._cache[t] for t in texts]) if texts else np.zeros((0, 0))


def _head() -> LogisticRegression:
    return LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=0)


class EncoderClassifier:
    def __init__(self, encoder: Encoder, mode: Mode = "frozen") -> None:
        self.encoder = encoder
        self.mode = mode
        self._head: LogisticRegression | None = None

    @property
    def labels(self) -> list[str]:
        if self._head is None:
            return []
        return [str(c) for c in self._head.classes_]

    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> "EncoderClassifier":
        if len(set(labels)) < 2:
            raise ValueError("a classifier needs at least two distinct labels")
        if self.mode != "frozen":
            raise NotImplementedError(f"mode {self.mode!r}")
        self._head = _head().fit(self.encoder.encode(list(texts)), list(labels))
        return self

    def predict_proba(self, text: str) -> list[tuple[str, float]]:
        if self._head is None:
            raise RuntimeError("classifier is not fitted")
        probs: Any = self._head.predict_proba(self.encoder.encode([text]))[0]
        return sorted(zip(self.labels, (float(p) for p in probs), strict=True), key=lambda x: -x[1])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"head": self._head, "mode": self.mode, "encoder": self.encoder.name}, path)

    @classmethod
    def load(cls, path: Path, encoder: Encoder) -> "EncoderClassifier":
        saved: dict[str, Any] = joblib.load(path)
        if saved["encoder"] != encoder.name:
            raise ValueError(
                f"classifier was trained with encoder {saved['encoder']!r}, got {encoder.name!r}"
            )
        clf = cls(encoder, mode=saved["mode"])
        clf._head = saved["head"]
        return clf


def download(target: Path = DEFAULT_ENCODER_DIR, model_id: str = DEFAULT_ENCODER_ID) -> str:
    """Fetch the pinned base model into `target` and record its Hugging Face commit."""
    from huggingface_hub import HfApi
    from sentence_transformers import SentenceTransformer

    revision = HfApi().model_info(model_id).sha or "unknown"
    model = SentenceTransformer(model_id, revision=revision, device="cpu")
    target.mkdir(parents=True, exist_ok=True)
    model.save(str(target))
    (target / "REVISION").write_text(revision + "\n")
    return revision


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.classification.encoder")
    parser.add_argument("command", choices=["download"])
    parser.add_argument("--to", type=Path, default=DEFAULT_ENCODER_DIR)
    args = parser.parse_args(argv)
    revision = download(args.to)
    print(f"{DEFAULT_ENCODER_ID}@{revision} → {args.to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
