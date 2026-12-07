"""Document scorecard (design: 2026-12-04-document-trainer-design.md): per label, precision on
emitted values (never the `unstated` fallback, which asserts nothing), recall over stated gold
values, coverage, accuracy and macro-F1 (abstentions count as the fallback), per-class scores.

The report keeps the message report's top level (`use_case`, `ontology_version`,
`languages.<lang>.labels.<name>` with numeric fields) so Studio renders it.
"""

from collections import Counter
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sklearn.metrics import f1_score, precision_recall_fscore_support

from app.core.contracts import InferenceRequest, LanguageCode, UseCase
from app.documents.dataset import load_document_dataset
from app.documents.labels import Prediction, applies, example_fields, gold_value

if TYPE_CHECKING:
    from app.inference.document import DocumentEngine

NO_VALUE = "<none>"


def _as_values(predictions: Sequence[Prediction | None], unstated: str | None) -> list[str]:
    return [p[0] if p else (unstated or NO_VALUE) for p in predictions]


def score_predictions(
    predictions: Sequence[Prediction | None],
    gold: Sequence[str],
    classes: Sequence[str],
    unstated: str | None,
) -> dict[str, Any]:
    emitted = [
        (p[0], g)
        for p, g in zip(predictions, gold, strict=True)
        if p and p[2] != "default" and p[0] != unstated
    ]
    correct = sum(v == g for v, g in emitted)
    stated = sum(g != unstated for g in gold)
    values = _as_values(predictions, unstated)
    n = len(gold)
    return {
        "precision": correct / len(emitted) if emitted else None,
        "recall": correct / stated if stated else None,
        "coverage": len(emitted) / n if n else 0.0,
        "accuracy": sum(v == g for v, g in zip(values, gold, strict=True)) / n if n else None,
        "macro_f1": float(
            f1_score(list(gold), values, labels=list(classes), average="macro", zero_division=0)
        )
        if n
        else None,
        "support": dict(Counter(gold)),
    }


def per_class(
    predictions: Sequence[Prediction | None],
    gold: Sequence[str],
    classes: Sequence[str],
    unstated: str | None,
) -> dict[str, dict[str, Any]]:
    present = [c for c in classes if c in set(gold)]
    if not present:
        return {}
    p, r, _, s = precision_recall_fscore_support(
        list(gold), _as_values(predictions, unstated), labels=present, zero_division=0
    )
    return {
        c: {"precision": float(pp), "recall": float(rr), "support": int(ss)}
        for c, pp, rr, ss in zip(present, p, r, s, strict=True)
    }


def _reference(header: Any) -> tuple[datetime, str]:
    tz = header.reference_timezone or "UTC"
    if header.reference_time:
        return datetime.fromisoformat(header.reference_time.replace("Z", "+00:00")), tz
    return datetime.now(UTC), tz


def evaluate_documents(
    *,
    use_case: UseCase,
    engine: "DocumentEngine",
    eval_paths: dict[LanguageCode, Path],
) -> dict[str, Any]:
    languages: dict[str, Any] = {}
    for lang, path in eval_paths.items():
        ds = load_document_dataset(path)
        reference_time, timezone = _reference(ds)
        rows: dict[str, tuple[list[Prediction | None], list[str]]] = {
            lb.name: ([], []) for lb in use_case.labels
        }
        for example in ds.examples:
            request = InferenceRequest(
                text=example.text,
                language=lang,
                reference_time=reference_time,
                timezone=timezone,
                fields={
                    k: v
                    for k, v in example_fields(example).items()
                    if k in use_case.input_fields and v is not None
                },
            )
            _, predictions = engine.predictions(request, lang)
            for label in use_case.labels:
                gold = gold_value(example, label)
                if gold is None or not applies(label, example.intent):
                    continue
                rows[label.name][0].append(predictions.get(label.name))
                rows[label.name][1].append(gold)
        labels: dict[str, Any] = {}
        classes: dict[str, Any] = {}
        for label in use_case.labels:
            preds, golds = rows[label.name]
            labels[label.name] = score_predictions(
                preds, golds, label.allowed_values, label.unstated
            )
            classes[label.name] = per_class(preds, golds, label.allowed_values, label.unstated)
        languages[lang] = {"examples": len(ds.examples), "labels": labels, "per_class": classes}
    return {
        "kind": "document",
        "use_case": use_case.name,
        "ontology_version": use_case.version,
        "languages": languages,
    }
