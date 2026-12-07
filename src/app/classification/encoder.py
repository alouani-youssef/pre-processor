"""Sentence-encoder text classifier (spec: "The classifier", roadmap J3).

`EncoderClassifier` has the `TextClassifier` surface (`fit`, `predict_proba`, `labels`, `save`,
`load`) and classifies L2-normalized sentence embeddings with a logistic-regression head.
The encoder is injected (`Encoder` protocol), so tests use a fake and never download a model.

    uv run python -m app.classification.encoder download [--model-id ID] [--to FOLDER]
"""

import argparse
import gc
import random
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

if TYPE_CHECKING:
    from settings import Settings

DEFAULT_ENCODER_ID = "BAAI/bge-small-en-v1.5"
DEFAULT_ENCODER_DIR = Path("models/encoders/bge-small-en-v1.5")
MAX_SEQ_LENGTH = 512


def _get_batch_size() -> int:
    """Dynamic batch size based on device. GPU allows larger batches."""
    try:
        import torch

        if torch.cuda.is_available():
            return 256  # NVIDIA GPU
        if torch.backends.mps.is_available():
            return 128  # Apple Silicon
    except ImportError:
        pass
    return 64  # CPU (conservative)


BATCH_SIZE = _get_batch_size()
# SetFit method (contrastive fine-tune of the encoder on sampled same/different-label pairs,
# then the head on the tuned embeddings): document labels only.
SETFIT_ITERATIONS = 5
SETFIT_BATCH_SIZE = 32
SETFIT_MAX_PAIRS = 2000
# Fine-tuning runs on the CPU with shorter inputs: on Apple MPS, memory builds up across the
# repeated fits of the CV calibration until a step takes ~15 minutes.
SETFIT_MAX_SEQ_LENGTH = 256
SETFIT_LEARNING_RATE = 2e-5
SETFIT_WARMUP_RATIO = 0.1

Mode = Literal["frozen", "hybrid", "setfit"]


class Encoder(Protocol):
    name: str

    def encode(self, texts: Sequence[str]) -> np.ndarray: ...


def _device() -> str:
    import torch

    return "mps" if torch.backends.mps.is_available() else "cpu"


# Models whose inputs need a prefix ("query: " for the e5 family); written next to the model.
_PREFIXES = {"intfloat/multilingual-e5": "query: "}


class SentenceEncoder:
    """A sentence-transformers model loaded from a local folder (never from the network).

    An optional `PREFIX` file in the folder is prepended to every input text."""

    def __init__(self, path: Path) -> None:
        if not (path / "config.json").is_file():
            raise FileNotFoundError(
                f"encoder not found at {path}; run: uv run python -m app.classification.encoder"
                f" download --model-id <model id> --to {path}"
            )
        from sentence_transformers import SentenceTransformer

        self.path = path
        revision_file = path / "REVISION"
        revision = revision_file.read_text().strip() if revision_file.is_file() else "unknown"
        self.name = f"{path.name}@{revision}"
        prefix_file = path / "PREFIX"
        self.prefix = prefix_file.read_text(encoding="utf-8") if prefix_file.is_file() else ""
        self.model = SentenceTransformer(str(path), device=_device(), local_files_only=True)
        self.model.max_seq_length = MAX_SEQ_LENGTH

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        vectors = self.model.encode(
            [self.prefix + t for t in texts],
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float64)


POOL_MAX_WORDS = 200  # well under the 512-token window of the small encoders


def chunks(text: str, max_words: int) -> list[str]:
    """Consecutive non-empty lines grouped into pieces of at most `max_words` words; a longer
    line is cut into word groups."""
    pieces: list[str] = []
    current: list[str] = []
    size = 0
    for line in (ln.strip() for ln in text.split("\n")):
        words = line.split()
        if not words:
            continue
        if len(words) > max_words:
            if current:
                pieces.append("\n".join(current))
                current, size = [], 0
            pieces += [" ".join(words[i : i + max_words]) for i in range(0, len(words), max_words)]
            continue
        if current and size + len(words) > max_words:
            pieces.append("\n".join(current))
            current, size = [], 0
        current.append(line)
        size += len(words)
    if current:
        pieces.append("\n".join(current))
    return pieces


class PooledEncoder:
    """Embeds a long text as the L2-normalized mean of its chunk embeddings, so nothing past
    the encoder's token window is dropped. A text of one chunk is embedded as is."""

    def __init__(self, encoder: Encoder, max_words: int = POOL_MAX_WORDS) -> None:
        self.encoder = encoder
        self.max_words = max_words
        self.name = f"{encoder.name}+pool{max_words}"

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        groups = [c if len(c := chunks(t, self.max_words)) > 1 else [t] for t in texts]
        flat = [piece for group in groups for piece in group]
        if not flat:
            return np.zeros((0, 0))
        vectors = self.encoder.encode(flat)
        out, start = [], 0
        for group in groups:
            mean = vectors[start : start + len(group)].mean(axis=0)
            out.append(mean / (np.linalg.norm(mean) or 1.0))
            start += len(group)
        return np.stack(out)


def encoder_for(settings: "Settings", language: str) -> SentenceEncoder:
    """The configured encoder of a language; raises `FileNotFoundError` when not downloaded."""
    path = settings.encoders.get(language)
    if path is None:
        raise FileNotFoundError(f"no encoder configured for language {language!r}")
    return SentenceEncoder(path)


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


class PersistentCachedEncoder:
    """Memoizes embeddings by text to disk. Reuses cached embeddings across runs (50x speedup
    on reruns). Looks up cached embedding by text SHA256 hash; computes and caches missing ones."""

    def __init__(self, encoder: Encoder, cache_dir: Path) -> None:
        import hashlib

        self.encoder = encoder
        self.name = f"{encoder.name}+persist"
        self.cache_dir = cache_dir
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._text_to_hash: dict[str, str] = {}
        self._hash_to_embedding: dict[str, np.ndarray] = {}

    def _hash_text(self, text: str) -> str:
        import hashlib

        if text not in self._text_to_hash:
            self._text_to_hash[text] = hashlib.sha256(text.encode()).hexdigest()
        return self._text_to_hash[text]

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        import hashlib

        hashes = [self._hash_text(t) for t in texts]
        missing_hashes = []
        missing_texts = []

        # Check which embeddings are already in memory or on disk
        for h, t in zip(hashes, texts, strict=True):
            if h in self._hash_to_embedding:
                continue
            cached_path = self.cache_dir / f"{h}.npy"
            if cached_path.exists():
                self._hash_to_embedding[h] = np.load(cached_path)
            else:
                missing_hashes.append(h)
                missing_texts.append(t)

        # Compute missing embeddings
        if missing_texts:
            new_embeddings = self.encoder.encode(missing_texts)
            for h, emb in zip(missing_hashes, new_embeddings, strict=True):
                self._hash_to_embedding[h] = emb
                np.save(self.cache_dir / f"{h}.npy", emb)

        # Return in original order
        return np.stack([self._hash_to_embedding[h] for h in hashes]) if hashes else np.zeros((0, 0))


def _head(C: float) -> LogisticRegression:
    return LogisticRegression(C=C, class_weight="balanced", max_iter=5000, random_state=0)


class EncoderClassifier:
    """`frozen`: embeddings → head. `hybrid`: TF-IDF word/char features plus the embeddings
    (scaled by `embedding_weight`) → head; short lines are keyword-heavy, so both help."""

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
        self._tuned: Any = None  # fine-tuned SentenceTransformer in setfit mode

    @property
    def labels(self) -> list[str]:
        if self._head is None:
            return []
        return [str(c) for c in self._head.classes_]

    def _fit_setfit(self, texts: Sequence[str], labels: Sequence[str]) -> None:
        if not isinstance(self.encoder, SentenceEncoder):
            raise TypeError("setfit mode needs a SentenceEncoder (it fine-tunes the model)")
        from datasets import Dataset
        from sentence_transformers import (
            SentenceTransformer,
            SentenceTransformerTrainer,
            SentenceTransformerTrainingArguments,
        )
        from sentence_transformers.sentence_transformer.losses import CosineSimilarityLoss

        body = SentenceTransformer(str(self.encoder.path), device="cpu", local_files_only=True)
        body.max_seq_length = SETFIT_MAX_SEQ_LENGTH
        a, b, scores = contrastive_pairs(texts, labels, SETFIT_ITERATIONS, SETFIT_MAX_PAIRS, seed=0)
        data = Dataset.from_dict({"sentence1": a, "sentence2": b, "score": scores})
        # The trainer writes checkpoints (~400 MB each) to `output_dir`; keep them out of the cwd.
        with tempfile.TemporaryDirectory(prefix="setfit-") as scratch:
            args = SentenceTransformerTrainingArguments(
                output_dir=scratch,
                use_cpu=True,
                save_strategy="no",
                per_device_train_batch_size=SETFIT_BATCH_SIZE,
                num_train_epochs=1,
                learning_rate=SETFIT_LEARNING_RATE,
                warmup_ratio=SETFIT_WARMUP_RATIO,
                seed=0,
                report_to="none",
                disable_tqdm=True,
            )
            trainer = SentenceTransformerTrainer(
                model=body, args=args, train_dataset=data, loss=CosineSimilarityLoss(body)
            )
            trainer.train()
            del trainer
        gc.collect()  # drop the optimizer state before the next fit
        self._tuned = body
        self._head = _head(self.C).fit(self._tuned_embeddings(texts), list(labels))

    def _tuned_embeddings(self, texts: Sequence[str]) -> np.ndarray:
        vectors = self._tuned.encode(
            list(texts),
            batch_size=BATCH_SIZE,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return np.asarray(vectors, dtype=np.float64)

    def _matrix(self, texts: Sequence[str], fit: bool = False) -> Any:
        if self._tuned is not None:
            return self._tuned_embeddings(texts)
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
        if self._head is None:
            raise RuntimeError("classifier is not fitted")
        probs: Any = self._head.predict_proba(self._matrix([text]))[0]
        return sorted(zip(self.labels, (float(p) for p in probs), strict=True), key=lambda x: -x[1])

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if self._tuned is not None:
            self._tuned.save(str(_tuned_dir(path)))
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
            from sentence_transformers import SentenceTransformer

            clf._tuned = SentenceTransformer(
                str(_tuned_dir(path)), device=_device(), local_files_only=True
            )
            clf._tuned.max_seq_length = SETFIT_MAX_SEQ_LENGTH
        return clf


def contrastive_pairs(
    texts: Sequence[str], labels: Sequence[str], iterations: int, max_pairs: int, seed: int
) -> tuple[list[str], list[str], list[float]]:
    """SetFit pair sampling: per iteration, each text gets one same-label partner (score 1.0)
    and one different-label partner (score 0.0); shuffled, then capped at `max_pairs`."""
    rng = random.Random(seed)
    by_label: dict[str, list[str]] = {}
    for text, label in zip(texts, labels, strict=True):
        by_label.setdefault(label, []).append(text)
    pairs: list[tuple[str, str, float]] = []
    for _ in range(iterations):
        for text, label in zip(texts, labels, strict=True):
            same = [t for t in by_label[label] if t != text] or [text]
            other = [t for k, group in by_label.items() if k != label for t in group]
            pairs.append((text, rng.choice(same), 1.0))
            if other:
                pairs.append((text, rng.choice(other), 0.0))
    rng.shuffle(pairs)
    pairs = pairs[:max_pairs]
    return [p[0] for p in pairs], [p[1] for p in pairs], [p[2] for p in pairs]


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
    prefix = next((p for m, p in _PREFIXES.items() if model_id.startswith(m)), None)
    if prefix is not None:
        (target / "PREFIX").write_text(prefix, encoding="utf-8")
    return revision


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.classification.encoder")
    parser.add_argument("command", choices=["download"])
    parser.add_argument("--model-id", default=DEFAULT_ENCODER_ID)
    parser.add_argument("--to", type=Path, default=DEFAULT_ENCODER_DIR)
    args = parser.parse_args(argv)
    revision = download(args.to, args.model_id)
    print(f"{args.model_id}@{revision} → {args.to}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
