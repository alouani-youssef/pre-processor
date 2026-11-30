"""Train and evaluate the message classifiers per language.

    uv run python -m app.classification [--language en|fr|all] [--out artifacts/classifiers]

Trains on the train split, evaluates on the eval split, writes `<out>/<lang>/<task>.joblib`
and `metrics.json`. Refuses to train on a dataset the validator rejects.
"""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support

from app.core.contracts import NONE_INTENT, UseCase
from app.datasets.validation import examples_of, validate, validate_split

from .model import TextClassifier

Sets = dict[str, tuple[list[str], list[str]]]


def build_sets(raw: Any, use_case: UseCase) -> Sets:
    """Training pairs per task: every example for intents; labelled ones for each label."""
    topic = next((lb for lb in use_case.labels if lb.name == "policy_topic"), None)
    sets: Sets = {"intent": ([], []), "policy_topic": ([], []), "feedback_rating": ([], [])}
    for e in examples_of(raw):
        text, intent = e.get("text"), e.get("intent")
        if not isinstance(text, str) or not isinstance(intent, str):
            continue
        sets["intent"][0].append(text)
        sets["intent"][1].append(intent)
        for a in e.get("entities") or []:
            value = str(a.get("normalized", a.get("value")))
            if a.get("type") == "policy_topic" and topic is not None:
                group = topic.group_of(value) if topic.groups else value
                if group is not None:
                    sets["policy_topic"][0].append(text)
                    sets["policy_topic"][1].append(group)
            elif a.get("type") == "feedback_rating":
                sets["feedback_rating"][0].append(text)
                sets["feedback_rating"][1].append(value)
    return sets


def _scores(gold: Sequence[str], pred: Sequence[str]) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(gold, pred)),
        "macro_f1": float(f1_score(gold, pred, average="macro", zero_division=0)),
    }


SWEEP = (0.2, 0.3, 0.4, 0.5, 0.6)


def _rejections(gold: Sequence[str], predicted: Sequence[str]) -> tuple[float | None, float | None]:
    """(share of out-of-scope messages rejected, share of in-scope messages wrongly rejected)."""
    out = [p for g, p in zip(gold, predicted, strict=True) if g == NONE_INTENT]
    ins = [p for g, p in zip(gold, predicted, strict=True) if g != NONE_INTENT]
    none_rejection = sum(p == NONE_INTENT for p in out) / len(out) if out else None
    false_rejection = sum(p == NONE_INTENT for p in ins) / len(ins) if ins else None
    return none_rejection, false_rejection


def evaluate_intents(
    gold: Sequence[str], best: Sequence[tuple[str, float]], threshold: float
) -> dict[str, Any]:
    argmax = [name for name, _ in best]

    def apply(th: float) -> list[str]:
        return [name if p >= th else NONE_INTENT for name, p in best]

    thresholded = apply(threshold)
    labels = sorted(set(gold) | set(thresholded))
    p, r, _, support = precision_recall_fscore_support(
        gold, thresholded, labels=labels, zero_division=0
    )
    none_rejection, false_rejection = _rejections(gold, thresholded)
    sweep = []
    for th in SWEEP:
        pred = apply(th)
        nr, fr = _rejections(gold, pred)
        sweep.append(
            {"threshold": th, **_scores(gold, pred), "none_rejection": nr, "false_rejection": fr}
        )
    return {
        "threshold": threshold,
        "argmax": _scores(gold, argmax),
        "thresholded": _scores(gold, thresholded),
        "none_rejection": none_rejection,
        "false_rejection": false_rejection,
        "sweep": sweep,
        "per_intent": {
            label: {"precision": float(pp), "recall": float(rr), "support": int(ss)}
            for label, pp, rr, ss in zip(labels, p, r, support, strict=True)
        },
    }


def train_language(train: Any, eval_: Any, use_case: UseCase, out: Path) -> dict[str, Any]:
    train_sets, eval_sets = build_sets(train, use_case), build_sets(eval_, use_case)
    metrics: dict[str, Any] = {}
    for task, (texts, labels) in train_sets.items():
        model = TextClassifier().fit(texts, labels)
        model.save(out / f"{task}.joblib")
        eval_texts, eval_labels = eval_sets[task]
        if not eval_texts:
            metrics[task] = {"eval_examples": 0}
            continue
        if task == "intent":
            best = [model.predict_proba(t)[0] for t in eval_texts]
            metrics[task] = evaluate_intents(eval_labels, best, use_case.thresholds.intent)
        else:
            pred = [model.predict_proba(t)[0][0] for t in eval_texts]
            metrics[task] = _scores(eval_labels, pred)
        metrics[task]["train_examples"] = len(texts)
        metrics[task]["eval_examples"] = len(eval_texts)
    return metrics


def _print(lang: str, m: dict[str, Any]) -> None:
    i = m["intent"]
    print(f"\n== {lang}")
    print(f"intent ({i['train_examples']} train / {i['eval_examples']} eval)")
    a = i["argmax"]
    print(f"  argmax:          accuracy {a['accuracy']:.1%}  macro F1 {a['macro_f1']:.3f}")
    print(
        f"  threshold {i['threshold']:.2f}:  accuracy {i['thresholded']['accuracy']:.1%}  "
        f"macro F1 {i['thresholded']['macro_f1']:.3f}"
    )
    if i["none_rejection"] is not None:
        print(
            f"  out-of-scope rejected {i['none_rejection']:.1%}   "
            f"in-scope wrongly rejected {i['false_rejection']:.1%}"
        )
    print("  threshold sweep (for Phase 7 calibration):")
    for row in i["sweep"]:
        nr = "n/a" if row["none_rejection"] is None else f"{row['none_rejection']:.0%}"
        fr = "n/a" if row["false_rejection"] is None else f"{row['false_rejection']:.0%}"
        print(
            f"    {row['threshold']:.1f}: macro F1 {row['macro_f1']:.3f}  "
            f"out-of-scope rejected {nr}  in-scope rejected {fr}"
        )
    for name, s in i["per_intent"].items():
        print(f"    {name:<26} P {s['precision']:.2f}  R {s['recall']:.2f}  n={s['support']}")
    for task in ("policy_topic", "feedback_rating"):
        t = m[task]
        if t.get("eval_examples"):
            print(
                f"{task} ({t['train_examples']} train / {t['eval_examples']} eval): "
                f"accuracy {t['accuracy']:.1%}  macro F1 {t['macro_f1']:.3f}"
            )


def main(argv: Sequence[str] | None = None) -> int:
    from app.datasets.registry import file_checksum
    from app.use_cases.loader import load_use_case

    parser = argparse.ArgumentParser(prog="python -m app.classification")
    parser.add_argument("--language", choices=["en", "fr", "all"], default="all")
    parser.add_argument(
        "--use-case", type=Path, default=Path("use_cases/reservation_management.yaml")
    )
    parser.add_argument("--out", type=Path, default=Path("artifacts/classifiers"))
    args = parser.parse_args(argv)

    use_case = load_use_case(args.use_case)
    languages = list(use_case.languages) if args.language == "all" else [args.language]
    for lang in languages:
        paths = {
            s: args.use_case.parent / lang / f"{use_case.name}_{s}.yaml" for s in ("train", "eval")
        }
        raw = {s: yaml.safe_load(p.read_text(encoding="utf-8")) for s, p in paths.items()}
        errors = [
            i
            for found in (
                validate(raw["train"], use_case),
                validate(raw["eval"], use_case),
                validate_split(raw["train"], raw["eval"]),
            )
            for i in found
            if i.severity == "error"
        ]
        if errors:
            print(
                f"{lang}: {len(errors)} dataset errors; run `python -m app.datasets validate`",
                file=sys.stderr,
            )
            return 1
        out = args.out / lang
        metrics = train_language(raw["train"], raw["eval"], use_case, out)
        metrics["dataset_versions"] = {
            s: {"version": raw[s]["dataset"]["version"], "checksum": file_checksum(p)}
            for s, p in paths.items()
        }
        (out / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
        _print(lang, metrics)
    return 0
