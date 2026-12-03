"""TF-IDF baseline for job description extraction, with precision-calibrated abstention.

    uv run python -m app.evaluation.jobs_baseline [--root uses_cases/job_description] \
        [--out artifacts/job_description/baseline/metrics.json] [--target 0.90]

Document labels and segment labels use the existing `TextClassifier`; each emits its top label
only above a threshold picked by cross-validation on train for the target precision.
Requirements come from the exact skills dictionary; every other field abstains.
"""

import argparse
import json
import time
from collections.abc import Callable, Hashable, Sequence
from pathlib import Path
from typing import Any, Protocol

from sklearn.model_selection import GroupKFold, KFold, StratifiedKFold

from app.classification.model import TextClassifier
from app.datasets.jobs import JobCase, near_duplicate_groups
from app.documents import (
    DictionaryMatch,
    DictionaryMatcher,
    DocDataset,
    DocExample,
    DocSegment,
    KeywordRules,
    load_document_dataset,
    segment,
)
from app.evaluation.calibration import DEFAULT_THRESHOLDS
from app.evaluation.jobs import UNKNOWN_SEGMENT, score_jobs, score_segments


class Classifier(Protocol):
    def fit(self, texts: Sequence[str], labels: Sequence[str]) -> Any: ...

    def predict_proba(self, text: str) -> list[tuple[str, float]]: ...


ClassifierFactory = Callable[[], Classifier]

LABELS = {"role_kind": "roleKind", "seniority": "seniority", "sponsorship": "sponsorship"}
SEGMENT_KINDS = {"req_main": "main", "req_must": "must", "req_nice": "nice"}
# Segments a skill may be emitted from; elsewhere (about, benefits, …) a mention is not a
# requirement. `unknown` (the segment model abstained) emits with kind None.
EMIT_FROM = frozenset({*SEGMENT_KINDS, "responsibilities", UNKNOWN_SEGMENT})


def pick_threshold(
    probs: Sequence[float],
    correct: Sequence[bool],
    target: float,
    grid: Sequence[float] = DEFAULT_THRESHOLDS,
) -> float | None:
    """Lowest threshold whose emitted predictions reach `target` precision; None = abstain."""
    for th in sorted(grid):
        emitted = [c for p, c in zip(probs, correct, strict=True) if p >= th]
        if emitted and sum(emitted) / len(emitted) >= target:
            return th
    return None


def cv_threshold(
    texts: Sequence[str],
    labels: Sequence[str],
    target: float,
    folds: int = 5,
    seed: int = 0,
    groups: Sequence[Hashable] | None = None,
    factory: ClassifierFactory = TextClassifier,
) -> float | None:
    """Out-of-fold calibration. With `groups`, items of one group never sit on both sides of a
    fold (duplicate lines, near-duplicate postings), so the threshold is not optimistic."""
    n = len(texts)
    if n < 2:
        return None
    if groups is not None:
        k = min(folds, len(set(groups)))
        if k < 2:
            return None
        splits = GroupKFold(n_splits=k).split(list(texts), list(labels), list(groups))
    else:
        k = min(folds, n)
        counts = {lb: labels.count(lb) for lb in set(labels)}
        splitter: StratifiedKFold | KFold = (
            StratifiedKFold(n_splits=k, shuffle=True, random_state=seed)
            if min(counts.values()) >= k
            else KFold(n_splits=k, shuffle=True, random_state=seed)
        )
        splits = splitter.split(list(texts), list(labels))
    probs: list[float] = []
    correct: list[bool] = []
    for train_idx, test_idx in splits:
        fold_labels = [labels[i] for i in train_idx]
        if len(set(fold_labels)) < 2:
            continue
        clf = factory()
        clf.fit([texts[i] for i in train_idx], fold_labels)
        for i in test_idx:
            top, p = clf.predict_proba(texts[i])[0]
            probs.append(p)
            correct.append(top == labels[i])
    return pick_threshold(probs, correct, target) if probs else None


class _Calibrated:
    """A classifier that emits its top label only at or above a CV-picked threshold."""

    def __init__(
        self,
        texts: Sequence[str],
        labels: Sequence[str],
        target: float,
        groups: Sequence[Hashable] | None = None,
        factory: ClassifierFactory = TextClassifier,
    ) -> None:
        self.threshold: float | None = None
        self.clf: Classifier | None = None
        if len(set(labels)) < 2:
            return
        self.clf = factory()
        self.clf.fit(texts, labels)
        self.threshold = cv_threshold(texts, labels, target, groups=groups, factory=factory)

    def predict(self, text: str) -> str | None:
        if self.clf is None or self.threshold is None:
            return None
        top, p = self.clf.predict_proba(text)[0]
        return top if p >= self.threshold else None


def _document_text(ex: DocExample) -> str:
    return f"{ex.title}\n{ex.text}"


def _segment_inputs(ex: DocExample) -> list[str]:
    headings = {(s.start, s.end): s.heading for s in segment(ex.text)}
    return [
        f"{headings.get((s.start, s.end)) or ''} | {ex.text[s.start : s.end]}" for s in ex.segments
    ]


def _as_written(m: DictionaryMatch) -> bool:
    """An ambiguous alias counts only as written *and* capitalised (REST, LLM, Go): a
    lower-case alias such as `agents` cannot tell the skill from the ordinary word."""
    return m.exact_case and m.text != m.text.lower()


def _requirements(
    ex: DocExample, segments: Sequence[DocSegment], matcher: DictionaryMatcher
) -> list[dict[str, Any]]:
    candidates: list[tuple[str, str, str | None]] = []  # (code, text, kind)
    for m in matcher.match(ex.title):
        if m.ambiguous and not _as_written(m):
            continue
        candidates.append((m.code, m.text, "main"))
    for m in matcher.match(ex.text):
        label = next((s.label for s in segments if s.start <= m.start < s.end), UNKNOWN_SEGMENT)
        if label not in EMIT_FROM:
            continue
        if m.ambiguous and not (_as_written(m) and label.startswith("req_")):
            continue
        candidates.append((m.code, m.text, SEGMENT_KINDS.get(label)))
    chosen: dict[str, tuple[str, str | None]] = {}
    for code, text, kind in candidates:
        if code not in chosen or (chosen[code][1] is None and kind is not None):
            chosen[code] = (text, kind)
    return [
        {"text": text, "code": code, "kind": kind, "domain": None, "years": None, "group": None}
        for code, (text, kind) in chosen.items()
    ]


def _abstained_job() -> dict[str, Any]:
    return {
        "openings": [],
        "yearsRequired": None,
        "contractMonths": None,
        "requirements": [],
        "groups": [],
        "requiredLanguages": [],
        "salary": None,
        "junkFlags": [],
    }


def run_baseline(
    root: Path,
    target_precision: float = 0.90,
    factory: ClassifierFactory = TextClassifier,
    classifier: str = "tfidf",
    segment_factory: ClassifierFactory | None = None,
) -> dict[str, Any]:
    """`factory` builds the document-label classifiers, `segment_factory` (default: the same)
    the segment classifier."""
    train: DocDataset = load_document_dataset(root / "en" / "train.yaml")
    eval_: DocDataset = load_document_dataset(root / "en" / "eval.yaml")
    matcher = DictionaryMatcher.from_yaml(root / "dictionaries" / "skills.yaml", "skills")

    # Near-duplicate postings (same employer intro) share a group, and so do their lines.
    doc_groups = near_duplicate_groups(
        [
            JobCase(id=ex.id, title=ex.title, description=ex.text, expected={})
            for ex in train.examples
        ]
    )
    label_models = {
        name: _Calibrated(
            [_document_text(ex) for ex in train.examples],
            [ex.labels.get(name, "unstated") for ex in train.examples],
            target_precision,
            groups=doc_groups,
            factory=factory,
        )
        for name in LABELS
    }
    seg_texts = [t for ex in train.examples for t in _segment_inputs(ex)]
    seg_labels = [s.label for ex in train.examples for s in ex.segments]
    seg_groups = [g for ex, g in zip(train.examples, doc_groups, strict=True) for _ in ex.segments]
    segment_model = _Calibrated(
        seg_texts,
        seg_labels,
        target_precision,
        groups=seg_groups,
        factory=segment_factory or factory,
    )

    rules_path = root / "dictionaries" / "title_rules.yaml"
    title_rules: dict[str, KeywordRules] = {}
    rule_reports: dict[str, Any] = {}
    if rules_path.is_file():
        for name in LABELS:
            rules = KeywordRules.from_yaml(rules_path, name)
            known = [ex for ex in train.examples if name in ex.labels]
            rule_reports[name] = rules.fit(
                [ex.title for ex in known], [ex.labels[name] for ex in known], target_precision
            )
            title_rules[name] = rules

    def label(name: str, ex: DocExample) -> str | None:
        rules = title_rules.get(name)
        ruled = rules.predict(ex.title) if rules is not None else None
        return ruled if ruled is not None else label_models[name].predict(_document_text(ex))

    predictions, predicted_segments = [], []
    for ex in eval_.examples:
        inputs = _segment_inputs(ex)
        segments = [
            DocSegment(start=s.start, end=s.end, label=segment_model.predict(t) or UNKNOWN_SEGMENT)
            for s, t in zip(ex.segments, inputs, strict=True)
        ]
        predicted_segments.append(segments)
        job = _abstained_job()
        job.update({field: label(name, ex) for name, field in LABELS.items()})
        job["requirements"] = _requirements(ex, segments, matcher)
        predictions.append(job)

    return {
        "jobs": score_jobs([ex.expected for ex in eval_.examples], predictions),
        "segments": score_segments([ex.segments for ex in eval_.examples], predicted_segments),
        "thresholds": {
            **{name: m.threshold for name, m in label_models.items()},
            "segments": segment_model.threshold,
        },
        "rules": rule_reports,
        "classifier": classifier,
        "target_precision": target_precision,
        "train": len(train.examples),
        "eval": len(eval_.examples),
    }


def _rows(result: dict[str, Any]) -> list[tuple[str, float, float, str]]:
    jobs = result["jobs"]
    rows = [
        (f"label {f}", s["precision"], s["coverage"], "coverage") for f, s in jobs["labels"].items()
    ]
    req = jobs["requirements"]
    rows += [
        ("requirement codes", req["codes"]["precision"], req["codes"]["recall"], "recall"),
        ("requirement kind", req["kind"]["precision"], req["kind"]["coverage"], "coverage"),
        ("requirement groups", req["groups"]["precision"], req["groups"]["recall"], "recall"),
        (
            "segments (micro)",
            result["segments"]["micro"]["precision"],
            result["segments"]["coverage"],
            "coverage",
        ),
    ]
    for name, s in jobs["openings"].items():
        rows.append((f"openings {name}", s["precision"], s["recall"], "recall"))
    for name in ("years", "salary", "contract_months", "required_languages"):
        rows.append((name, jobs[name]["precision"], jobs[name]["recall"], "recall"))
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.evaluation.jobs_baseline")
    parser.add_argument("--root", type=Path, default=Path("uses_cases/job_description"))
    parser.add_argument(
        "--out", type=Path, default=Path("artifacts/job_description/baseline/metrics.json")
    )
    parser.add_argument("--target", type=float, default=0.90)
    parser.add_argument("--classifier", choices=["tfidf", "encoder", "setfit"], default="tfidf")
    args = parser.parse_args(argv)

    factory: ClassifierFactory = TextClassifier
    if args.classifier in ("encoder", "setfit"):
        from app.classification.encoder import (
            DEFAULT_ENCODER_DIR,
            CachedEncoder,
            EncoderClassifier,
            Mode,
            SentenceEncoder,
        )

        encoder = CachedEncoder(SentenceEncoder(DEFAULT_ENCODER_DIR))  # one cache per run

        # Chosen by grouped CV on train only (docs/data/2026-12-03-j3-encoder.md).
        base = encoder.encoder  # setfit fine-tunes the model itself, so it skips the cache
        doc_mode: Mode = "setfit" if args.classifier == "setfit" else "frozen"

        def factory() -> Classifier:
            return EncoderClassifier(encoder if doc_mode == "frozen" else base, doc_mode, C=100.0)

        def segment_factory() -> Classifier:
            return EncoderClassifier(encoder, mode="hybrid", C=10.0, embedding_weight=0.5)

    started = time.perf_counter()
    result = run_baseline(
        args.root,
        args.target,
        factory,
        args.classifier,
        segment_factory if args.classifier != "tfidf" else None,
    )
    result["seconds"] = round(time.perf_counter() - started, 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(
        f"{args.classifier}: train {result['train']}, eval {result['eval']}, "
        f"target precision {args.target}, {result['seconds']}s"
    )
    print(f"{'field':<26}{'precision':>10}{'second':>10}")
    for name, precision, second, kind in _rows(result):
        print(f"{name:<26}{precision:>10.3f}{second:>10.3f}  ({kind})")
    uncoded = result["jobs"]["requirements"]["uncoded_recall"]
    print(f"uncoded requirement recall (out of scope): {uncoded:.3f}")
    print(f"thresholds: {result['thresholds']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
