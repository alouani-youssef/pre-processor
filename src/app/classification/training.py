"""Train and evaluate the message classifiers per language.

    uv run python -m app.classification [--language en|fr|all] [--version VERSION]

Trains on the train split, evaluates on the eval split, writes
`<out>/<use_case>/<version>/classifiers/<lang>/<task>.joblib` and `metrics.json`. Refuses
to train on a dataset the validator rejects. Each language is written to a temporary folder
and swapped in only when it fully succeeds.
"""

import argparse
import json
import shutil
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from sklearn.metrics import accuracy_score, f1_score, precision_recall_fscore_support

from app.artifacts import artifact_version_dir, new_model_version
from app.core.contracts import NONE_INTENT, LanguageCode, UseCase
from app.datasets.validation import examples_of, validate, validate_split

from .model import TextClassifier, prepare
from .rating import explicit_rating

Sets = dict[str, tuple[list[str], list[str]]]
TASKS = ("intent", "policy_topic", "feedback_rating")
# A rating classifier must see the digits ("4/5"); the others generalise better without.
MASK_DIGITS = {"intent": True, "policy_topic": True, "feedback_rating": False}
SWEEP = (0.2, 0.3, 0.4, 0.5, 0.6)


def build_sets(raw: Any, use_case: UseCase) -> Sets:
    """Training pairs per task, one row per message.

    `policy_topic` trains on the group of the message's first topic (a message can name
    several); `policy_topic_gold` keeps all its groups, joined by "|", for scoring.
    """
    topic = next((lb for lb in use_case.labels if lb.name == "policy_topic"), None)
    sets: Sets = {task: ([], []) for task in (*TASKS, "policy_topic_gold")}
    for e in examples_of(raw):
        text, intent = e.get("text"), e.get("intent")
        if not isinstance(text, str) or not isinstance(intent, str):
            continue
        sets["intent"][0].append(text)
        sets["intent"][1].append(intent)
        groups: list[str] = []
        rating: str | None = None
        for a in e.get("entities") or []:
            if not isinstance(a, dict):
                continue
            value = str(a.get("normalized", a.get("value")))
            if a.get("type") == "policy_topic" and topic is not None:
                group = topic.group_of(value) if topic.groups else value
                if group is not None and group not in groups:
                    groups.append(group)
            elif a.get("type") == "feedback_rating" and rating is None:
                rating = value
        if groups:
            sets["policy_topic"][0].append(text)
            sets["policy_topic"][1].append(groups[0])
            sets["policy_topic_gold"][0].append(text)
            sets["policy_topic_gold"][1].append("|".join(sorted(groups)))
        if rating is not None:
            sets["feedback_rating"][0].append(text)
            sets["feedback_rating"][1].append(rating)
    return sets


def is_base(texts: Sequence[str]) -> list[bool]:
    """False for a message that wraps another message of the same set ("checking in about:
    <another eval message>"). Wrapped copies are easier and double-count errors."""
    prepared = [prepare(t) for t in texts]
    return [
        not any(j != i and other and other in mine for j, other in enumerate(prepared))
        for i, mine in enumerate(prepared)
    ]


def _scores(gold: Sequence[str], pred: Sequence[str]) -> dict[str, float]:
    return {
        "accuracy": float(accuracy_score(gold, pred)),
        "macro_f1": float(f1_score(gold, pred, average="macro", zero_division=0)),
    }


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
    """Macro F1 is over the intents present (gold or predicted), `none` included."""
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


def evaluate_labels(
    gold: Sequence[str], pred: Sequence[str], classes: Sequence[str]
) -> dict[str, Any]:
    """`gold` entries may hold several acceptable labels joined by "|": any match counts.
    Macro F1 is over the fixed `classes` (against the first acceptable label)."""
    hits = [p in g.split("|") for g, p in zip(gold, pred, strict=True)]
    primary = [p if hit else g.split("|")[0] for g, p, hit in zip(gold, pred, hits, strict=True)]
    return {
        "accuracy": sum(hits) / len(hits) if hits else 0.0,
        "macro_f1": float(
            f1_score(primary, pred, labels=list(classes), average="macro", zero_division=0)
        ),
        "classes": len(classes),
    }


def train_language(
    train: Any, eval_: Any, use_case: UseCase, out: Path, language: LanguageCode = "en"
) -> dict[str, Any]:
    train_sets, eval_sets = build_sets(train, use_case), build_sets(eval_, use_case)
    metrics: dict[str, Any] = {}
    for task in TASKS:
        texts, labels = train_sets[task]
        if len(set(labels)) < 2:
            metrics[task] = {"skipped": "fewer than 2 classes in training"}
            continue
        model = TextClassifier(mask_digits=MASK_DIGITS[task]).fit(texts, labels)
        model.save(out / f"{task}.joblib")
        eval_texts, eval_labels = eval_sets["policy_topic_gold" if task == "policy_topic" else task]
        result: dict[str, Any] = {"train_examples": len(texts), "eval_examples": len(eval_texts)}
        if eval_texts:
            if task == "intent":
                best = [model.predict_proba(t)[0] for t in eval_texts]
                result |= evaluate_intents(eval_labels, best, use_case.thresholds.intent)
                base = is_base(eval_texts)
                base_gold = [g for g, b in zip(eval_labels, base, strict=True) if b]
                base_pred = [p for (p, _), b in zip(best, base, strict=True) if b]
                result["base_sentences"] = (
                    {"examples": len(base_gold), **_scores(base_gold, base_pred)}
                    if base_gold
                    else {"examples": 0}
                )
            else:
                pred = [model.predict_proba(t)[0][0] for t in eval_texts]
                result |= evaluate_labels(eval_labels, pred, model.labels)
                if task == "feedback_rating":
                    # Runtime design: a written rating wins; the classifier is the fallback.
                    explicit = [explicit_rating(t, language) for t in eval_texts]
                    hybrid = [e or p for e, p in zip(explicit, pred, strict=True)]
                    result["hybrid"] = {
                        **evaluate_labels(eval_labels, hybrid, model.labels),
                        "explicit": sum(e is not None for e in explicit),
                    }
        metrics[task] = result
    return metrics


def _print(lang: str, m: dict[str, Any]) -> None:
    i = m["intent"]
    print(f"\n== {lang}")
    print(f"intent ({i['train_examples']} train / {i['eval_examples']} eval)")
    a, b = i["argmax"], i["base_sentences"]
    if not b["examples"]:
        b = {"examples": 0, "accuracy": float("nan"), "macro_f1": float("nan")}
    print(f"  best guess:      accuracy {a['accuracy']:.1%}  macro F1 {a['macro_f1']:.3f}")
    print(
        f"  base sentences:  accuracy {b['accuracy']:.1%}  macro F1 {b['macro_f1']:.3f}"
        f"  ({b['examples']} eval messages that wrap no other)"
    )
    t = i["thresholded"]
    print(
        f"  threshold {i['threshold']:.2f}:  accuracy {t['accuracy']:.1%}  "
        f"macro F1 {t['macro_f1']:.3f}"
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
        r = m[task]
        if "skipped" in r:
            print(f"{task}: skipped ({r['skipped']})")
        elif r.get("eval_examples"):
            if "hybrid" in r:
                h = r["hybrid"]
                print(
                    f"{task}: written rating + classifier fallback: accuracy {h['accuracy']:.1%}"
                    f" ({h['explicit']}/{r['eval_examples']} messages state a rating)"
                )
            print(
                f"{task} ({r['train_examples']} train / {r['eval_examples']} eval messages, "
                f"{r['classes']} classes): accuracy {r['accuracy']:.1%}  "
                f"macro F1 {r['macro_f1']:.3f}"
            )


def main(argv: Sequence[str] | None = None) -> int:
    from app.datasets.registry import file_checksum
    from app.use_cases.loader import load_use_case

    parser = argparse.ArgumentParser(prog="python -m app.classification")
    parser.add_argument("--language", choices=["en", "fr", "all"], default="all")
    parser.add_argument(
        "--use-case", type=Path, default=Path("uses_cases/reservation_management/def.yaml")
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path("uses_cases/reservation_management"),
        help="dataset folder (default: uses_cases/reservation_management)",
    )
    parser.add_argument("--version")
    parser.add_argument("--out", type=Path, default=Path("artifacts"))
    args = parser.parse_args(argv)

    use_case = load_use_case(args.use_case)
    version = args.version or new_model_version()
    languages: list[LanguageCode] = (
        list(use_case.languages) if args.language == "all" else [args.language]
    )
    loaded: dict[LanguageCode, tuple[dict[str, Path], dict[str, Any]]] = {}
    for lang in languages:  # validate every language before training any
        paths = {
            s: args.root / lang / f"{s}.yaml" for s in ("train", "eval")
        }
        missing = [str(p) for p in paths.values() if not p.exists()]
        if missing:
            print(f"{lang}: missing {', '.join(missing)}", file=sys.stderr)
            return 1
        raw = {s: yaml.safe_load(p.read_text(encoding="utf-8")) for s, p in paths.items()}
        found = [
            *validate(raw["train"], use_case),
            *validate(raw["eval"], use_case),
            *validate_split(raw["train"], raw["eval"]),
        ]
        errors = [i for i in found if i.severity == "error"]
        if errors:
            print(
                f"{lang}: {len(errors)} dataset errors; run `python -m app.datasets validate`",
                file=sys.stderr,
            )
            return 1
        loaded[lang] = (paths, raw)

    for lang, (paths, raw) in loaded.items():
        target = artifact_version_dir(args.out, use_case.name, version) / "classifiers" / lang
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{lang}-", dir=target.parent))
        try:
            metrics = train_language(raw["train"], raw["eval"], use_case, staging, lang)
            metrics["dataset_versions"] = {
                s: {"version": raw[s]["dataset"]["version"], "checksum": file_checksum(p)}
                for s, p in paths.items()
            }
            metrics["use_case"] = {"name": use_case.name, "version": use_case.version}
            metrics["model_version"] = version
            (staging / "metrics.json").write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
            if target.exists():
                print(f"{lang}: model artifacts already exist for version {version}", file=sys.stderr)
                return 1
            staging.rename(target)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
        _print(lang, metrics)
    return 0
