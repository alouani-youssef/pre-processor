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
# SetFit (contrastive fine-tune of the encoder, then the head): document labels only.
SETFIT_ITERATIONS = 5
SETFIT_BATCH_SIZE = 32
SETFIT_MAX_PAIRS = 2000

Mode = Literal["frozen", "hybrid", "setfit"]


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


def _head(C: float) -> LogisticRegression:
    return LogisticRegression(C=C, class_weight="balanced", max_iter=5000, random_state=0)


class EncoderClassifier:
    """`frozen`: embeddings → head. `hybrid`: TF-IDF word/char features plus the embeddings
    (scaled by `embedding_weight`) → head; job lines are keyword-heavy, so both help."""

    def __init__(
        self,
        encoder: Encoder,
        mode: Mode = "frozen",
        C: float = 1.0,
        embedding_weight: float = 0.5,
    ) -> None:
        self.encoder = encoder
        self.mode = mode
        self.C = C
        self.embedding_weight = embedding_weight
        self._head: LogisticRegression | None = None
        self._features: Any = None  # fitted TF-IDF FeatureUnion in hybrid mode
        self._setfit: Any = None  # fine-tuned SetFitModel in setfit mode

    @property
    def labels(self) -> list[str]:
        if self._setfit is not None:
            return [str(c) for c in self._setfit.labels]
        if self._head is None:
            return []
        return [str(c) for c in self._head.classes_]

    def _fit_setfit(self, texts: Sequence[str], labels: Sequence[str]) -> None:
        if not isinstance(self.encoder, SentenceEncoder):
            raise TypeError("setfit mode needs a SentenceEncoder (it fine-tunes the model)")
        from datasets import Dataset
        from setfit import SetFitModel, Trainer, TrainingArguments

        classes = sorted(set(labels))
        model = SetFitModel.from_pretrained(
            str(self.encoder.path),
            labels=classes,
            local_files_only=True,
            head_params={"C": self.C, "class_weight": "balanced", "max_iter": 5000},
        )
        pairs = SETFIT_ITERATIONS * len(texts) * 2
        args = TrainingArguments(
            num_iterations=SETFIT_ITERATIONS,
            batch_size=SETFIT_BATCH_SIZE,
            num_epochs=1,
            max_steps=-(-SETFIT_MAX_PAIRS // SETFIT_BATCH_SIZE) if pairs > SETFIT_MAX_PAIRS else -1,
            seed=0,
            report_to="none",
        )
        data = Dataset.from_dict({"text": list(texts), "label": list(labels)})
        Trainer(model=model, args=args, train_dataset=data).train()
        self._setfit = model

    def _matrix(self, texts: Sequence[str], fit: bool = False) -> Any:
        embeddings = self.encoder.encode(list(texts))
        if self.mode == "frozen":
            return embeddings
        from scipy.sparse import csr_matrix, hstack  # type: ignore[import-untyped]

        from .model import _pipeline, prepare

        prepared = [prepare(t) for t in texts]
        if fit:
            self._features = _pipeline().named_steps["features"]
            sparse = self._features.fit_transform(prepared)
        else:
            sparse = self._features.transform(prepared)
        return hstack([sparse, csr_matrix(embeddings * self.embedding_weight)]).tocsr()

    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> "EncoderClassifier":
        if len(set(labels)) < 2:
            raise ValueError("a classifier needs at least two distinct labels")
        if self.mode == "setfit":
            self._fit_setfit(texts, labels)
            return self
        self._head = _head(self.C).fit(self._matrix(texts, fit=True), list(labels))
        return self

    def predict_proba(self, text: str) -> list[tuple[str, float]]:
        if self._setfit is not None:
            row = self._setfit.predict_proba([text], as_numpy=True)[0]
            ranked = zip(self.labels, (float(p) for p in row), strict=True)
            return sorted(ranked, key=lambda x: -x[1])
        if self._head is None:
            raise RuntimeError("classifier is not fitted")
        probs: Any = self._head.predict_proba(self._matrix([text]))[0]
        return sorted(zip(self.labels, (float(p) for p in probs), strict=True), key=lambda x: -x[1])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if self._setfit is not None:
            self._setfit.save_pretrained(str(_tuned_dir(path)))
        joblib.dump(
            {
                "head": self._head,
                "features": self._features,
                "mode": self.mode,
                "C": self.C,
                "embedding_weight": self.embedding_weight,
                "encoder": self.encoder.name,
            },
            path,
        )

    @classmethod
    def load(cls, path: Path, encoder: Encoder) -> "EncoderClassifier":
        saved: dict[str, Any] = joblib.load(path)
        if saved["encoder"] != encoder.name:
            raise ValueError(
                f"classifier was trained with encoder {saved['encoder']!r}, got {encoder.name!r}"
            )
        clf = cls(encoder, saved["mode"], saved["C"], saved["embedding_weight"])
        clf._head = saved["head"]
        clf._features = saved["features"]
        if saved["mode"] == "setfit":
            from setfit import SetFitModel

            clf._setfit = SetFitModel.from_pretrained(str(_tuned_dir(path)), local_files_only=True)
        return clf


def _tuned_dir(path: Path) -> Path:
    """Where a setfit classifier saved at `path` keeps its fine-tuned encoder."""
    return path.parent / f"{path.stem}-encoder"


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
