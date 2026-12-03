"""Precision-first, field-level scorecard for job description extraction.

Gold and predictions use the shape of `jobs/<lang>/cases/*.json → expected`. A prediction
abstains with `None` (a label, a requirement `kind`, a scalar) or by leaving an item out, and
abstaining costs recall or coverage, never precision.
"""

import json
from collections import Counter
from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from typing import Any

from sklearn.metrics import f1_score

from app.documents import DocSegment

LABEL_FIELDS = ("roleKind", "seniority", "sponsorship")
UNKNOWN_SEGMENT = "unknown"
_ABSTAIN = "__abstain__"

Job = Mapping[str, Any]


def prf(tp: int, n_pred: int, n_gold: int) -> dict[str, float]:
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


UNSTATED = "unstated"


def score_labels(gold: Sequence[str | None], pred: Sequence[str | None]) -> dict[str, Any]:
    """Precision over emitted labels, coverage over gold; a gold `None` item is skipped.

    `*_informative` leave out `unstated`: a predicted `unstated` is not counted as emitted,
    and coverage is over the gold items that state a value.
    """
    pairs = [(g, p) for g, p in zip(gold, pred, strict=True) if g is not None]
    return _score_present([g for g, _ in pairs], [p for _, p in pairs])


def _score_present(gold: list[str], pred: list[str | None]) -> dict[str, Any]:
    emitted = [(g, p) for g, p in zip(gold, pred, strict=True) if p is not None]
    correct = sum(g == p for g, p in emitted)
    per_class = {}
    for cls in sorted(set(gold) | {p for _, p in emitted}):
        support = sum(g == cls for g in gold)
        n_pred = sum(p == cls for _, p in emitted)
        tp = sum(g == p == cls for g, p in emitted)
        per_class[cls] = {
            "support": support,
            "precision": tp / n_pred if n_pred else 0.0,
            "recall": tp / support if support else 0.0,
        }
    informative = [(g, p) for g, p in emitted if p != UNSTATED]
    stated = [g for g in gold if g != UNSTATED]
    stated_emitted = [p for g, p in informative if g != UNSTATED]
    mapped = [p if p is not None else _ABSTAIN for p in pred]
    macro = (
        f1_score(gold, mapped, labels=sorted(set(gold)), average="macro", zero_division=0)
        if gold
        else 0.0
    )
    return {
        "precision": correct / len(emitted) if emitted else 0.0,
        "coverage": len(emitted) / len(gold) if gold else 0.0,
        "accuracy": correct / len(gold) if gold else 0.0,
        "macro_f1": float(macro) if gold else 0.0,
        "precision_informative": (
            sum(g == p for g, p in informative) / len(informative) if informative else 0.0
        ),
        "coverage_informative": len(stated_emitted) / len(stated) if stated else 0.0,
        "per_class": per_class,
    }


def _set_prf(gold: Iterable[set[Hashable]], pred: Iterable[set[Hashable]]) -> dict[str, float]:
    tp = n_pred = n_gold = 0
    for g, p in zip(gold, pred, strict=True):
        tp, n_pred, n_gold = tp + len(g & p), n_pred + len(p), n_gold + len(g)
    return prf(tp, n_pred, n_gold)


def _codes(job: Job) -> dict[str, str | None]:
    """code -> kind of the first requirement with that code."""
    out: dict[str, str | None] = {}
    for r in job.get("requirements") or []:
        if r.get("code"):
            out.setdefault(r["code"], r.get("kind"))
    return out


def _groups(job: Job) -> set[Hashable]:
    mins = {g["id"]: g.get("min") for g in job.get("groups") or []}
    members: dict[str, set[str]] = {}
    for r in job.get("requirements") or []:
        if r.get("group"):
            members.setdefault(r["group"], set()).add(r.get("code") or r["text"].casefold())
    return {(frozenset(m), mins.get(gid)) for gid, m in members.items()}


def _arrangements(job: Job) -> set[Hashable]:
    return {
        a for o in job.get("openings") or [] for a in o.get("arrangements") or [] if a != "unstated"
    }


def _place_key(place: Mapping[str, Any]) -> tuple[Any, ...]:
    kind = place.get("kind")
    if kind == "country":
        return ("country", place.get("code"))
    if kind == "region":
        return ("region", str(place.get("name", "")).casefold())
    if kind == "city":
        return ("city", str(place.get("name", "")).casefold(), place.get("countryCode"))
    return (str(kind),)


def _places(job: Job) -> set[Hashable]:
    return {_place_key(p) for o in job.get("openings") or [] for p in o.get("places") or []}


def _strictness(job: Job) -> set[Hashable]:
    return {
        o.get("placeStrictness")
        for o in job.get("openings") or []
        if o.get("placeStrictness") not in (None, "unstated")
    }


def _scalar(
    gold: Sequence[Job], pred: Sequence[Job], value: Callable[[Job], Any]
) -> dict[str, float]:
    tp = n_pred = n_gold = 0
    for g, p in zip(gold, pred, strict=True):
        gv, pv = value(g), value(p)
        n_gold += gv is not None
        n_pred += pv is not None
        tp += gv is not None and gv == pv
    return prf(tp, n_pred, n_gold)


def _years(job: Job) -> Any:
    y = job.get("yearsRequired") or {}
    value = (y.get("min"), y.get("max"))
    return None if value == (None, None) else value


def _salary(job: Job) -> Any:
    s = job.get("salary") or {}
    value = tuple(s.get(k) for k in ("min", "max", "currency", "period"))
    return None if all(v is None for v in value) else value


def score_jobs(gold: Sequence[Job], pred: Sequence[Job]) -> dict[str, Any]:
    gold_codes = [_codes(g) for g in gold]
    pred_codes = [_codes(p) for p in pred]
    matched = kind_emitted = kind_correct = 0
    for g, p in zip(gold_codes, pred_codes, strict=True):
        for code in g.keys() & p.keys():
            matched += 1
            if p[code] is not None:
                kind_emitted += 1
                kind_correct += p[code] == g[code]

    uncoded = [
        {r["text"].casefold() for r in g.get("requirements") or [] if not r.get("code")}
        for g in gold
    ]
    predicted_uncoded = [
        {r["text"].casefold() for r in p.get("requirements") or [] if not r.get("code")}
        for p in pred
    ]
    uncoded_scores = _set_prf(uncoded, predicted_uncoded)

    return {
        "labels": {
            f: score_labels([g.get(f) for g in gold], [p.get(f) for p in pred])
            for f in LABEL_FIELDS
        },
        "requirements": {
            "codes": _set_prf((set(g) for g in gold_codes), (set(p) for p in pred_codes)),
            "kind": {
                "precision": kind_correct / kind_emitted if kind_emitted else 0.0,
                "coverage": kind_emitted / matched if matched else 0.0,
            },
            "groups": _set_prf(map(_groups, gold), map(_groups, pred)),
            "uncoded": uncoded_scores,
            "uncoded_recall": uncoded_scores["recall"],
        },
        "openings": {
            "arrangements": _set_prf(map(_arrangements, gold), map(_arrangements, pred)),
            "places": _set_prf(map(_places, gold), map(_places, pred)),
            "strictness": _set_prf(map(_strictness, gold), map(_strictness, pred)),
        },
        "years": _scalar(gold, pred, _years),
        "salary": _scalar(gold, pred, _salary),
        "contract_months": _scalar(gold, pred, lambda j: j.get("contractMonths")),
        "required_languages": _set_prf(
            (
                {json.dumps(x, sort_keys=True) for x in g.get("requiredLanguages") or []}
                for g in gold
            ),
            (
                {json.dumps(x, sort_keys=True) for x in p.get("requiredLanguages") or []}
                for p in pred
            ),
        ),
        "documents": len(gold),
    }


def score_segments(
    gold: Sequence[Sequence[DocSegment]], pred: Sequence[Sequence[DocSegment]]
) -> dict[str, Any]:
    tp: Counter[str] = Counter()
    n_pred: Counter[str] = Counter()
    n_gold: Counter[str] = Counter()
    total = emitted = spurious = 0  # spurious: predicted spans that are not gold spans
    for g_doc, p_doc in zip(gold, pred, strict=True):
        predicted = {(s.start, s.end): s.label for s in p_doc}
        gold_spans = {(s.start, s.end) for s in g_doc}
        for span, label in predicted.items():
            if span not in gold_spans and label != UNKNOWN_SEGMENT:
                spurious += 1
                n_pred[label] += 1
        for s in g_doc:
            total += 1
            n_gold[s.label] += 1
            label = predicted.get((s.start, s.end), UNKNOWN_SEGMENT)
            if label == UNKNOWN_SEGMENT:
                continue
            emitted += 1
            n_pred[label] += 1
            tp[label] += label == s.label
    labels = sorted(set(n_gold) | set(n_pred))
    return {
        "per_label": {
            lb: {**prf(tp[lb], n_pred[lb], n_gold[lb]), "support": n_gold[lb]} for lb in labels
        },
        "micro": prf(sum(tp.values()), emitted + spurious, total),
        "coverage": emitted / total if total else 0.0,
    }
