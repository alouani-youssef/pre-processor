"""A deterministic stand-in for a sentence encoder: hashed bag-of-words, L2-normalized."""

import hashlib
from collections.abc import Sequence

import numpy as np

DIM = 64


class FakeEncoder:
    def __init__(self, name: str = "fake@0") -> None:
        self.name = name
        self.calls = 0

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        self.calls += 1
        out = np.zeros((len(texts), DIM))
        for i, text in enumerate(texts):
            for word in text.lower().split():
                out[i, int(hashlib.md5(word.encode()).hexdigest(), 16) % DIM] += 1.0
            out[i, 0] += 1e-3  # an empty text still has a direction
        return out / np.linalg.norm(out, axis=1, keepdims=True)
