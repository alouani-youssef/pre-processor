"""Coverage of a dataset against the targets in ROADMAP "Data work". Informational only."""

from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from app.core.contracts import NONE_INTENT, UseCase

from .validation import examples_of

Split = Literal["train", "eval"]

# ROADMAP "Data work": training 40-50 per intent, each slot of an intent at least 15 times;
# eval at least 20 per intent; `none` 30-50 out-of-scope messages.
TRAIN_PER_INTENT = 40
EVAL_PER_INTENT = 20
TRAIN_PER_SLOT = 15
NONE_MIN, NONE_MAX = 30, 50


@dataclass(frozen=True)
class Shortfall:
    target: str
    have: int
    want: int
    message: str


@dataclass
class Coverage:
    split: Split
    intents: Counter[str] = field(default_factory=Counter)
    slots: Counter[tuple[str, str]] = field(default_factory=Counter)
    labels: Counter[tuple[str, str]] = field(default_factory=Counter)
    shortfalls: list[Shortfall] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        """A JSON-ready summary, stored with each registered dataset version."""
        return {
            "split": self.split,
            "intents": dict(sorted(self.intents.items())),
            "slots": {f"{i}.{s}": n for (i, s), n in sorted(self.slots.items())},
            "labels": {f"{i}.{lb}": n for (i, lb), n in sorted(self.labels.items())},
            "shortfalls": [asdict(sf) for sf in self.shortfalls],
        }


def coverage(raw: dict[str, Any], use_case: UseCase, split: Split) -> Coverage:
    cov = Coverage(split=split)
    label_names = {lb.name for lb in use_case.labels}
    for e in examples_of(raw):
        intent = e.get("intent")
        entities = e.get("entities") or []
        if not isinstance(intent, str) or not isinstance(entities, list):
            continue  # malformed: `validate` reports it
        cov.intents[intent] += 1
        annotations = [
            a for a in entities if isinstance(a, dict) and isinstance(a.get("type"), str)
        ]
        types = {a["type"] for a in annotations}
        for t in types & label_names:
            cov.labels[(intent, t)] += sum(a["type"] == t for a in annotations)
        # A slot counts once per example when any entity or label it accepts is annotated.
        for slot in use_case.slots_for(intent):
            accepted = {slot.name, *slot.accepted_entities, *slot.accepted_labels}
            if slot.accepts_roles:
                accepted = {slot.name}  # role slots are annotated under their own name
            if types & accepted:
                cov.slots[(intent, slot.name)] += 1

    def short(target: str, have: int, want: int, message: str | None = None) -> None:
        cov.shortfalls.append(
            Shortfall(target, have, want, message or f"{have} examples, target {want}")
        )

    per_intent = TRAIN_PER_INTENT if split == "train" else EVAL_PER_INTENT
    for intent in (i.name for i in use_case.intents):
        have = cov.intents[intent]
        if intent == NONE_INTENT:
            want = NONE_MIN if split == "train" else EVAL_PER_INTENT
            if have < want:
                short("intent none", have, want)
            elif split == "train" and have > NONE_MAX:
                short(
                    "intent none",
                    have,
                    NONE_MAX,
                    f"{have} examples, more than the {NONE_MAX} maximum",
                )
            continue
        if have < per_intent:
            short(f"intent {intent}", have, per_intent)
        if split == "train":
            for slot in use_case.slots_for(intent):
                count = cov.slots[(intent, slot.name)]
                if count < TRAIN_PER_SLOT:
                    short(f"slot {intent}.{slot.name}", count, TRAIN_PER_SLOT)
    return cov
