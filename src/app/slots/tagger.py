"""spaCy span tagger for slots (design: 2026-11-30-slot-tagger-design.md).

`spancat_singlelabel` over 1–16-token candidates, with the medium models' static vectors.
Tokens inside an extractor entity get a placeholder NORM (`__time__`, `__reference__`…), so
"7 PM" and "8:30 PM" look alike to the model while their word vectors stay.
"""

import random
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy
import spacy
from spacy.language import Language
from spacy.tokens import Doc, Span
from spacy.training import Example
from spacy.util import minibatch
from thinc.api import fix_random_seed

from app.core.contracts import Entity
from app.core.contracts._base import FrozenModel

SPANS_KEY = "slots"
MAX_SPAN_TOKENS = 16
MODELS = {"en": "en_core_web_md", "fr": "fr_core_news_md"}
_EXCLUDE = [
    "tok2vec",
    "tagger",
    "morphologizer",
    "parser",
    "senter",
    "attribute_ruler",
    "lemmatizer",
    "ner",
]


class TaggedSpan(FrozenModel):
    slot: str
    start: int
    end: int
    text: str
    score: float


@dataclass
class SlotExample:
    text: str
    entities: list[Entity]
    spans: list[tuple[int, int, str]] = field(default_factory=list)  # (start, end, slot)


def load_language(language: str) -> Language:
    """Tokenizer, vocabulary and 300-dim static vectors of the language's medium model."""
    nlp = spacy.load(MODELS[language], exclude=_EXCLUDE)
    # The medium model's config asks `initialize` to fetch lexeme_norm tables from the optional
    # spacy-lookups-data package. The tagger sets its own norms, so skip that step, and drop
    # the label readers of the excluded components.
    nlp.config["initialize"]["lookups"] = None
    nlp.config["initialize"]["components"] = {}
    return nlp


def build_doc(nlp: Language, text: str, entities: Sequence[Entity]) -> Doc:
    doc = nlp.make_doc(text)
    for e in entities:
        span = doc.char_span(e.start, e.end, alignment_mode="expand")
        for token in span or []:
            token.norm_ = f"__{e.type}__"
    return doc


def _spancat_config() -> dict[str, Any]:
    return {
        "spans_key": SPANS_KEY,
        "allow_overlap": False,
        "suggester": {
            "@misc": "spacy.ngram_suggester.v1",
            "sizes": list(range(1, MAX_SPAN_TOKENS + 1)),
        },
        "model": {
            "@architectures": "spacy.SpanCategorizer.v1",
            "reducer": {"@layers": "spacy.mean_max_reducer.v1", "hidden_size": 128},
            "scorer": {"@layers": "Softmax.v2"},
            "tok2vec": {
                "@architectures": "spacy.Tok2Vec.v2",
                "embed": {
                    "@architectures": "spacy.MultiHashEmbed.v2",
                    "width": 96,
                    "rows": [5000, 1000, 2500, 1000],
                    "attrs": ["NORM", "PREFIX", "SUFFIX", "SHAPE"],
                    "include_static_vectors": True,
                },
                "encode": {
                    "@architectures": "spacy.MaxoutWindowEncoder.v2",
                    "width": 96,
                    "window_size": 1,
                    "maxout_pieces": 3,
                    "depth": 4,
                },
            },
        },
    }


def _example(nlp: Language, ex: SlotExample) -> Example:
    predicted = build_doc(nlp, ex.text, ex.entities)
    reference = build_doc(nlp, ex.text, ex.entities)
    spans = [
        reference.char_span(s, e, label=slot, alignment_mode="expand") for s, e, slot in ex.spans
    ]
    reference.spans[SPANS_KEY] = [s for s in spans if s is not None]
    return Example(predicted, reference)


def span_f1(
    gold: Sequence[set[tuple[int, int, str]]], pred: Sequence[set[tuple[int, int, str]]]
) -> float:
    tp = sum(len(g & p) for g, p in zip(gold, pred, strict=True))
    n_pred, n_gold = sum(len(p) for p in pred), sum(len(g) for g in gold)
    if not n_pred or not n_gold or not tp:
        return 0.0
    precision, recall = tp / n_pred, tp / n_gold
    return 2 * precision * recall / (precision + recall)


class SlotTagger:
    def __init__(self, nlp: Language) -> None:
        self.nlp = nlp

    @property
    def labels(self) -> list[str]:
        pipe: Any = self.nlp.get_pipe("spancat_singlelabel")
        return sorted(pipe.labels)

    @classmethod
    def train(
        cls,
        language: str,
        train: Sequence[SlotExample],
        dev: Sequence[SlotExample],
        epochs: int = 40,
        patience: int = 8,
        min_epochs: int = 15,
        seed: int = 0,
        progress: dict[str, int] | None = None,
    ) -> "SlotTagger":
        """Train with a fixed seed; with a dev set, keep the epoch with the best span F1.

        The dev score is small and noisy (~65 messages) and plateaus early, so training never
        stops before `min_epochs`, then stops after `patience` epochs without improvement.
        """
        fix_random_seed(seed)
        nlp = load_language(language)
        spancat: Any = nlp.add_pipe("spancat_singlelabel", config=_spancat_config())
        for label in sorted({slot for ex in train for _, _, slot in ex.spans}):
            spancat.add_label(label)
        examples = [_example(nlp, ex) for ex in train]
        nlp.initialize(lambda: examples)
        tagger = cls(nlp)
        rng = random.Random(seed)
        best, best_f1, stale = nlp.to_bytes(), -1.0, 0
        for epoch in range(1, epochs + 1):
            if progress is not None:
                progress["epochs"] = epoch
            rng.shuffle(examples)
            for batch in minibatch(examples, size=16):  # type: ignore[no-untyped-call]
                nlp.update(batch, drop=0.2)
            if not dev:
                continue
            f1 = tagger.evaluate_f1(dev)
            if f1 > best_f1:
                best, best_f1, stale = nlp.to_bytes(), f1, 0
            else:
                stale += 1
                if stale >= patience and epoch >= min_epochs:
                    break
        if dev:
            nlp.from_bytes(best)
        return tagger

    def tag(
        self, text: str, entities: Sequence[Entity], allowed: Collection[str] | None = None
    ) -> list[TaggedSpan]:
        if not text.strip():
            return []
        doc = self.nlp(build_doc(self.nlp, text, entities))
        group = doc.spans.get(SPANS_KEY, [])
        scores = group.attrs.get("scores", []) if len(group) else []
        out = []
        for span, score in zip(group, scores, strict=False):
            if allowed is not None and span.label_ not in allowed:
                continue
            # spancat_singlelabel stores each score as a one-element array (shape (n, 1)).
            out.append(_tagged(span, float(numpy.asarray(score).reshape(-1)[0])))
        return sorted(out, key=lambda s: s.start)

    def evaluate_f1(self, examples: Sequence[SlotExample]) -> float:
        gold = [set(ex.spans) for ex in examples]
        pred = [
            {(s.start, s.end, s.slot) for s in self.tag(ex.text, ex.entities)} for ex in examples
        ]
        return span_f1(gold, pred)

    def save(self, path: Path) -> None:
        self.nlp.to_disk(path)

    @classmethod
    def load(cls, path: Path) -> "SlotTagger":
        return cls(spacy.load(path))


def _tagged(span: Span, score: float) -> TaggedSpan:
    return TaggedSpan(
        slot=span.label_,
        start=span.start_char,
        end=span.end_char,
        text=span.text,
        score=min(max(score, 0.0), 1.0),
    )
