"""Train and evaluate the slot tagger per language (Duckling must be running).

    uv run python -m app.slots [--language en|fr|all] [--version VERSION] [--duckling-url http://localhost:8000]

Extractor entities come from the runtime two-pass extraction, so training sees the same clues
as inference. Writes versioned artifacts atomically under `artifacts/<use_case>/<version>/slots/`.
"""

import argparse
import json
import shutil
import sys
import tempfile
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Protocol

import yaml

from app.artifacts import artifact_version_dir, new_model_version
from app.classification.model import prepare
from app.classification.training import is_base
from app.core.contracts import Entity, LanguageCode, UseCase
from app.core.interfaces import EntityExtractor
from app.datasets.validation import examples_of, validate, validate_split

from .tagger import SlotExample, SlotTagger, TaggedSpan

Extract = Callable[[str], list[Entity]]
Labelled = tuple[SlotExample, str]  # (example, gold intent)
GoldValues = dict[tuple[int, int], Any]  # annotated span → its normalized value (or its text)


class Tagger(Protocol):
    def tag(
        self, text: str, entities: Sequence[Entity], allowed: Any = None
    ) -> list[TaggedSpan]: ...


def allowed_labels(use_case: UseCase, intent: str) -> set[str]:
    """Span labels an intent can fill: role slots by name, other slots by accepted entity."""
    labels: set[str] = set()
    for slot in use_case.slots_for(intent):
        labels |= {slot.name} if slot.accepts_roles else set(slot.accepted_entities)
    return labels


def gold_values(raw_example: dict[str, Any]) -> GoldValues:
    return {
        (a["start"], a["end"]): a.get("normalized", a["value"])
        for a in raw_example.get("entities") or []
        if isinstance(a, dict) and "start" in a
    }


def examples_from(raw: Any, extract: Extract) -> list[tuple[SlotExample, str, str]]:
    out = []
    for e in examples_of(raw):
        text = e["text"]
        spans = [
            (a["start"], a["end"], a["type"])
            for a in e.get("entities") or []
            if isinstance(a, dict) and "start" in a
        ]
        out.append(
            (SlotExample(text=text, entities=extract(text), spans=spans), e["intent"], e["id"])
        )
    return out


# A base sentence makes up at least this share of a wrapped variant's characters.
BASE_SHARE = 0.5


def _groups(texts: Sequence[str]) -> list[int]:
    """Group id per text: a wrapped variant ("please: <sentence>") joins the base sentence it
    contains (after `prepare`). The base must be most of the message (a wrapper adds a short
    prefix or suffix), so a short generic message like "hello" links nothing. Union-find:
    texts identical once digits are masked ("table for 4" / "table for 6") cannot cycle."""
    prepared = [prepare(t) for t in texts]
    parent = list(range(len(texts)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, mine in enumerate(prepared):
        for j, other in enumerate(prepared):
            if j != i and other and len(other) >= BASE_SHARE * len(mine) and other in mine:
                a, b = root(i), root(j)
                if a != b:
                    parent[max(a, b)] = min(a, b)
    return [root(i) for i in range(len(texts))]


def split_dev(
    examples: Sequence[SlotExample], fraction: float = 0.1
) -> tuple[list[SlotExample], list[SlotExample]]:
    """Deterministic dev split by base-sentence group, so no variant of a dev sentence is
    trained on."""
    groups = _groups([e.text for e in examples])
    roots = sorted(set(groups))
    dev_roots = set(roots[:: max(1, round(1 / fraction))]) if fraction > 0 else set()
    train = [e for e, g in zip(examples, groups, strict=True) if g not in dev_roots]
    dev = [e for e, g in zip(examples, groups, strict=True) if g in dev_roots]
    return train, dev


def _prf(tp: int, n_pred: int, n_gold: int) -> dict[str, float]:
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    return {"precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0}


def evaluate(tagger: Tagger, examples: Sequence[Labelled], use_case: UseCase) -> dict[str, Any]:
    """Exact-span precision/recall/F1 per slot, with predictions filtered to the gold intent."""
    tp: dict[str, int] = defaultdict(int)
    n_pred: dict[str, int] = defaultdict(int)
    n_gold: dict[str, int] = defaultdict(int)
    for ex, intent in examples:
        gold = set(ex.spans)
        pred = {
            (s.start, s.end, s.slot)
            for s in tagger.tag(ex.text, ex.entities, allowed_labels(use_case, intent))
        }
        for _, _, slot in gold:
            n_gold[slot] += 1
        for _, _, slot in pred:
            n_pred[slot] += 1
        for _, _, slot in gold & pred:
            tp[slot] += 1
    slots = sorted(set(n_gold) | set(n_pred))
    return {
        "per_slot": {s: {**_prf(tp[s], n_pred[s], n_gold[s]), "support": n_gold[s]} for s in slots},
        "micro": _prf(sum(tp.values()), sum(n_pred.values()), sum(n_gold.values())),
    }


def _gold_slot(use_case: UseCase, intent: str, annotation_type: str) -> str | None:
    for slot in use_case.slots_for(intent):
        if annotation_type == slot.name or (
            not slot.accepts_roles and annotation_type in slot.accepted_entities
        ):
            return slot.name
    return None


def evaluate_values(
    tagger: Tagger,
    items: Sequence[tuple[SlotExample, str, GoldValues]],
    use_case: UseCase,
    ctx: Any = None,
) -> dict[str, Any]:
    """End to end (6b): tag, resolve, and compare each annotated value with its slot's value."""
    from datetime import UTC, datetime

    from app.core.contracts import ProcessingContext, SlotStatus

    from .resolution import resolve_slots

    ctx = ctx or ProcessingContext(
        language="en",
        reference_time=datetime(2026, 11, 30, tzinfo=UTC),
        timezone="UTC",
        locale="en_US",
    )
    per_slot: dict[str, dict[str, int]] = defaultdict(
        lambda: {"correct": 0, "wrong": 0, "not_filled": 0, "total": 0}
    )
    states: dict[str, int] = defaultdict(int)
    for ex, intent, gold in items:
        spans = tagger.tag(ex.text, ex.entities, allowed_labels(use_case, intent))
        resolved = resolve_slots(intent, spans, ex.entities, use_case, ctx)
        for value in resolved.slots.values():
            states[value.status.value] += 1
        for start, end, annotation_type in ex.spans:
            slot = _gold_slot(use_case, intent, annotation_type)
            if slot is None:
                continue
            row = per_slot[slot]
            row["total"] += 1
            got = resolved.slots[slot]
            if got.status not in (SlotStatus.FILLED, SlotStatus.NEEDS_CONFIRMATION):
                row["not_filled"] += 1
                continue
            expected = gold.get((start, end))
            role = any(sl.name == slot and sl.accepts_roles for sl in use_case.slots_for(intent))
            # Only a before/after slot holds {field: value}; a rating {value, scale} is one value.
            values = (
                list(got.value.values()) if role and isinstance(got.value, dict) else [got.value]
            )
            row["correct" if any(v == expected for v in values) else "wrong"] += 1
    total = sum(r["total"] for r in per_slot.values())
    correct = sum(r["correct"] for r in per_slot.values())
    return {
        "accuracy": correct / total if total else 0.0,
        "per_slot": {k: dict(v) for k, v in sorted(per_slot.items())},
        "states": dict(sorted(states.items())),
    }


def _print(lang: str, m: dict[str, Any]) -> None:
    e, b = m["eval"], m["eval_base_sentences"]
    print(
        f"\n== {lang}  ({m['train_examples']} train, {m['dev_examples']} dev, "
        f"{m['eval_examples']} eval; stopped after epoch {m['epochs_run']})"
    )
    print(f"  micro F1 {e['micro']['f1']:.3f}   on base sentences {b['micro']['f1']:.3f}")
    print(f"  {'slot':<22}{'P':>6}{'R':>6}{'F1':>7}{'n':>6}")
    for slot, s in e["per_slot"].items():
        print(
            f"  {slot:<22}{s['precision']:>6.2f}{s['recall']:>6.2f}{s['f1']:>7.2f}{s['support']:>6}"
        )
    v = m.get("values")
    if v:
        print(f"  end-to-end values (tag + resolve, gold intent): {v['accuracy']:.1%} correct")
        for slot, r in v["per_slot"].items():
            print(
                f"    {slot:<22} correct {r['correct']:>3}/{r['total']:<3} wrong {r['wrong']:>3}"
                f"  not filled {r['not_filled']:>3}"
            )
        print(f"  slot states: {v['states']}")


def _extractor(duckling_url: str, use_case: UseCase, language: LanguageCode) -> tuple[Extract, Any]:
    import httpx

    from app.extraction.aggregation import resolve
    from app.extraction.candidates import extract_candidates
    from app.extraction.constraints import check
    from app.extraction.dictionary import StatusDictionary
    from app.extraction.duckling import DucklingExtractor
    from app.extraction.patterns import (
        EmailExtractor,
        PhoneExtractor,
        RatingExtractor,
        ReferenceExtractor,
    )

    client = httpx.Client(timeout=10)
    status = next((d for d in use_case.entities if d.type == "status"), None)
    first: list[EntityExtractor] = [
        ReferenceExtractor(),
        EmailExtractor(),
        PhoneExtractor(),
        RatingExtractor(),
    ]
    if status is not None:
        first.append(StatusDictionary(status.aliases or {}, status.allowed_values or []))
    then = [DucklingExtractor(client, duckling_url)]
    ctx_holder: dict[str, Any] = {}

    def extract(text: str) -> list[Entity]:
        ctx = ctx_holder["ctx"]
        found = resolve(extract_candidates(text, ctx, first, then)).entities
        return check(found, use_case.entities, ctx)  # `fits`, as at runtime

    ctx_holder["language"] = language
    return extract, (client, ctx_holder)


def main(argv: Sequence[str] | None = None) -> int:
    from datetime import datetime

    from app.core.contracts import ProcessingContext
    from app.core.exceptions import ExternalServiceError
    from app.use_cases.loader import load_use_case
    from settings import get_settings

    parser = argparse.ArgumentParser(prog="python -m app.slots")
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
    parser.add_argument("--duckling-url", help="defaults to DUCKLING_URL")
    args = parser.parse_args(argv)

    use_case = load_use_case(args.use_case)
    version = args.version or new_model_version()
    duckling_url = args.duckling_url or get_settings().duckling_url
    languages: list[LanguageCode] = (
        list(use_case.languages) if args.language == "all" else [args.language]
    )
    loaded: dict[LanguageCode, dict[str, Any]] = {}
    for lang in languages:
        raw = {}
        for split in ("train", "eval"):
            path = args.root / lang / f"{split}.yaml"
            if not path.exists():
                print(f"{lang}: missing {path}", file=sys.stderr)
                return 1
            raw[split] = yaml.safe_load(path.read_text(encoding="utf-8"))
        issues = [
            *validate(raw["train"], use_case),
            *validate(raw["eval"], use_case),
            *validate_split(raw["train"], raw["eval"]),
        ]
        if any(i.severity == "error" for i in issues):
            print(f"{lang}: dataset errors; run `python -m app.datasets validate`", file=sys.stderr)
            return 1
        loaded[lang] = raw

    for lang, raw in loaded.items():
        extract, (client, holder) = _extractor(duckling_url, use_case, lang)
        try:
            built: dict[str, list[tuple[SlotExample, str, str]]] = {}
            for split in ("train", "eval"):
                header = raw[split]["dataset"]
                holder["ctx"] = ProcessingContext(
                    language=lang,
                    reference_time=datetime.fromisoformat(
                        header["reference_time"].replace("Z", "+00:00")
                    ),
                    timezone=header["reference_timezone"],
                    locale="en_US" if lang == "en" else "fr_FR",
                )
                built[split] = examples_from(raw[split], extract)
            eval_ctx = holder["ctx"]  # the eval split's reference time and timezone
        except ExternalServiceError as exc:
            print(
                f"Duckling is not reachable at {duckling_url} ({exc}). Start it with "
                "`docker compose up -d duckling`; on your machine use "
                "--duckling-url http://localhost:8000.",
                file=sys.stderr,
            )
            return 1
        finally:
            client.close()

        train_all = [ex for ex, _, _ in built["train"]]
        train, dev = split_dev(train_all)
        epochs_run: dict[str, int] = {}
        tagger = SlotTagger.train(lang, train, dev, progress=epochs_run)
        eval_labelled = [(ex, intent) for ex, intent, _ in built["eval"]]
        gold_by_id = {e["id"]: gold_values(e) for e in examples_of(raw["eval"])}
        value_items = [(ex, intent, gold_by_id[eid]) for ex, intent, eid in built["eval"]]
        base = is_base([ex.text for ex, _ in eval_labelled])
        metrics = {
            "train_examples": len(train),
            "dev_examples": len(dev),
            "eval_examples": len(eval_labelled),
            "epochs_run": epochs_run.get("epochs", 0),
            "eval": evaluate(tagger, eval_labelled, use_case),
            "eval_base_sentences": evaluate(
                tagger, [x for x, b in zip(eval_labelled, base, strict=True) if b], use_case
            ),
            "values": evaluate_values(tagger, value_items, use_case, eval_ctx),
            "labels": tagger.labels,
            "use_case": {"name": use_case.name, "version": use_case.version},
            "model_version": version,
            "dataset_versions": {s: raw[s]["dataset"]["version"] for s in ("train", "eval")},
        }
        target = artifact_version_dir(args.out, use_case.name, version) / "slots" / lang
        target.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(tempfile.mkdtemp(prefix=f".{lang}-", dir=target.parent))
        try:
            tagger.save(staging / "model")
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
