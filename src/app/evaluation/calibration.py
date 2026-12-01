"""Threshold calibration for intent (`none`) and slot confidence (Phase 7)."""

from collections.abc import Sequence
from typing import Any

from sklearn.metrics import accuracy_score, f1_score

from app.classification.training import evaluate_intents
from app.core.contracts import NONE_INTENT, Entity, ProcessingContext, UseCase
from app.slots.resolution import resolve_slots
from app.slots.tagger import TaggedSpan
from app.slots.training import _gold_slot

DEFAULT_THRESHOLDS: tuple[float, ...] = tuple(round(0.20 + 0.05 * i, 2) for i in range(15))


def calibrate_intent_threshold(
    gold: Sequence[str],
    best: Sequence[tuple[str, float]],
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> dict[str, Any]:
    """Select the intent threshold maximizing macro F1 (tie-break: lowest false rejection)."""
    if not gold:
        return {"best_threshold": 0.5, "macro_f1": 0.0, "sweep": []}
    report = evaluate_intents(gold, best, threshold=0.5)

    sweep: list[dict[str, Any]] = []
    for th in thresholds:
        pred = [name if p >= th else NONE_INTENT for name, p in best]
        out = [p for g, p in zip(gold, pred, strict=True) if g == NONE_INTENT]
        ins = [p for g, p in zip(gold, pred, strict=True) if g != NONE_INTENT]
        nr = sum(p == NONE_INTENT for p in out) / len(out) if out else None
        fr = sum(p == NONE_INTENT for p in ins) / len(ins) if ins else None
        sweep.append(
            {
                "threshold": th,
                "accuracy": float(accuracy_score(gold, pred)),
                "macro_f1": float(f1_score(gold, pred, average="macro", zero_division=0)),
                "none_rejection": nr,
                "false_rejection": fr,
            }
        )

    winner = max(
        sweep,
        key=lambda row: (
            row["macro_f1"],
            -(row["false_rejection"] if row["false_rejection"] is not None else 0.0),
            -abs(row["threshold"] - 0.5),
        ),
    )
    return {
        "best_threshold": winner["threshold"],
        "macro_f1": winner["macro_f1"],
        "accuracy": winner["accuracy"],
        "none_rejection": winner["none_rejection"],
        "false_rejection": winner["false_rejection"],
        "default_0_50": {
            "macro_f1": report["thresholded"]["macro_f1"],
            "none_rejection": report["none_rejection"],
            "false_rejection": report["false_rejection"],
        },
        "sweep": sweep,
    }


def _gold_by_slot(use_case: UseCase, intent: str, raw_example: dict[str, Any]) -> dict[str, Any]:
    gold: dict[str, Any] = {}
    for ann in raw_example.get("entities") or []:
        if not isinstance(ann, dict) or "type" not in ann:
            continue
        slot = _gold_slot(use_case, intent, ann["type"])
        if slot is not None:
            gold[slot] = ann.get("normalized", ann["value"])
    return gold


def _slot_value_f1(
    samples: Sequence[
        tuple[str, Sequence[TaggedSpan], Sequence[Entity], ProcessingContext, dict[str, Any]]
    ],
    use_case: UseCase,
    threshold: float,
) -> dict[str, float]:
    patched = use_case.model_copy(
        update={"thresholds": use_case.thresholds.model_copy(update={"slot": threshold})}
    )
    tp = fp = fn = 0
    for intent, spans, entities, ctx, gold in samples:
        resolved = resolve_slots(intent, spans, entities, patched, ctx)
        pred = {
            name: sv.value
            for name, sv in resolved.slots.items()
            if sv.value is not None and sv.status.value in ("filled", "needs_confirmation")
        }
        for name in set(gold) | set(pred):
            g_val = gold.get(name)
            p_val = pred.get(name)
            if g_val is not None and p_val is not None:
                if p_val == g_val:
                    tp += 1
                else:
                    fp += 1
                    fn += 1
            elif p_val is not None:
                fp += 1
            elif g_val is not None:
                fn += 1
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def calibrate_slot_threshold(
    samples: Sequence[
        tuple[str, Sequence[TaggedSpan], Sequence[Entity], ProcessingContext, dict[str, Any]]
    ],
    use_case: UseCase,
    thresholds: Sequence[float] = DEFAULT_THRESHOLDS,
) -> dict[str, Any]:
    """Select the slot confidence threshold maximizing end-to-end slot value F1."""
    if not samples:
        return {"best_threshold": use_case.thresholds.slot, "f1": 0.0, "sweep": []}
    parsed = [
        (intent, spans, entities, ctx, _gold_by_slot(use_case, intent, raw))
        for intent, spans, entities, ctx, raw in samples
    ]
    sweep: list[dict[str, Any]] = []
    for th in thresholds:
        scores = _slot_value_f1(parsed, use_case, th)
        sweep.append({"threshold": th, **scores})
    winner = max(
        sweep,
        key=lambda row: (row["f1"], -abs(row["threshold"] - use_case.thresholds.slot)),
    )
    return {
        "best_threshold": winner["threshold"],
        "f1": winner["f1"],
        "precision": winner["precision"],
        "recall": winner["recall"],
        "sweep": sweep,
    }
