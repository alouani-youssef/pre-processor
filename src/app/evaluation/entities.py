"""Layer 1–2 scorecard: extracted entities against the annotated spans.

Usage (Duckling must be running):
    uv run python -m app.evaluation.entities [--split eval|train|all] [--language en|fr|all]
"""

import argparse
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.core.contracts import EntityDefinition, LanguageCode, ProcessingContext
from app.core.exceptions import ExternalServiceError
from app.core.interfaces import EntityExtractor
from app.extraction.aggregation import resolve
from app.extraction.candidates import extract_candidates
from app.extraction.constraints import check

# Datasets still use the pre-v3 name for explicit ratings (data work: rename to stated_rating).
_ANNOTATION_ALIASES = {"feedback_rating": "stated_rating"}
_SKIPPED_TYPES = {"person", "text"}
# The datasets carry no `normalized` for these; the annotated text is the value to compare.
# (Phones are annotated as written, "0612345678", not in E.164, so they stay n/a.)
_VALUE_IS_TEXT = {"email", "reference"}
Example = tuple[ProcessingContext, dict[str, Any]]


@dataclass
class Row:
    annotated: int = 0
    exact: int = 0
    overlapping: int = 0
    value_ok: int = 0
    value_checked: int = 0


@dataclass
class EntityReport:
    rows: dict[str, Row] = field(default_factory=dict)
    rejected: Counter[str] = field(default_factory=Counter)
    merged: int = 0
    examples: int = 0


def _same_value(type_: str, annotated: Any, extracted: Any) -> bool | None:
    """None when the dataset carries no normalized value to compare."""
    if annotated is None:
        return None
    if type_ == "rating":
        if not isinstance(extracted, dict):
            return False
        if isinstance(annotated, dict):  # {value, scale}: both must match
            return float(extracted.get("value", -1)) == float(annotated.get("value", -2)) and (
                extracted.get("scale") == annotated.get("scale")
            )
        return str(extracted.get("value")) == str(annotated)
    if type_ == "email":
        return str(extracted).lower() == str(annotated).lower()
    if type_ == "reference":
        return str(extracted).upper() == str(annotated).upper()
    return str(extracted) == str(annotated)


def _annotated_value(type_: str, ann: dict[str, Any]) -> Any:
    if ann.get("normalized") is not None:
        return ann["normalized"]
    return ann.get("value") if type_ in _VALUE_IS_TEXT else None


def evaluate(
    examples: Sequence[Example],
    extractors: Sequence[EntityExtractor],
    definitions: Sequence[EntityDefinition],
    then: Sequence[EntityExtractor] = (),
) -> EntityReport:
    """`extractors` run on the text; `then` (Duckling) on the text with their spans blanked."""
    by_name = {d.name: d for d in definitions}
    report = EntityReport()
    for ctx, example in examples:
        report.examples += 1
        text = example["text"]
        candidates = extract_candidates(text, ctx, first=extractors, then=then)
        resolved = resolve(candidates)
        found = check(resolved.entities, definitions, ctx)
        report.merged += sum(len(e.metadata.get("also_found_by", [])) for e in found)
        for r in resolved.rejected:
            report.rejected[f"{r.entity.type} lost to {r.beaten_by.type}"] += 1
        for ann in example.get("entities") or []:
            name = _ANNOTATION_ALIASES.get(ann["type"], ann["type"])
            definition = by_name.get(name)
            if definition is None or "start" not in ann or definition.type in _SKIPPED_TYPES:
                continue
            row = report.rows.setdefault(name, Row())
            row.annotated += 1
            same_type = [e for e in found if e.type == definition.type]
            exact = [e for e in same_type if (e.start, e.end) == (ann["start"], ann["end"])]
            overlapping = [e for e in same_type if e.start < ann["end"] and ann["start"] < e.end]
            if exact:
                row.exact += 1
            elif overlapping:
                row.overlapping += 1
            # The value is judged on every entity touching the span: the slot tagger picks
            # the tokens later, and the overlapping entity supplies the value.
            verdicts = [
                _same_value(definition.type, _annotated_value(definition.type, ann), e.value)
                for e in (exact or overlapping)
            ]
            if any(v is not None for v in verdicts):
                row.value_checked += 1
                row.value_ok += any(v is True for v in verdicts)
    return report


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def format_report(report: EntityReport) -> str:
    lines = [
        f"{report.examples} messages",
        "",
        f"{'entity':<20}{'annotated':>10}{'exact span':>12}{'overlap':>10}{'found':>8}"
        f"{'right value':>13}",
    ]
    for name, row in sorted(report.rows.items()):
        value = _pct(row.value_ok, row.value_checked)
        lines.append(
            f"{name:<20}{row.annotated:>10}{_pct(row.exact, row.annotated):>12}"
            f"{_pct(row.overlapping, row.annotated):>10}"
            f"{_pct(row.exact + row.overlapping, row.annotated):>8}{value:>13}"
        )
    lines += ["", f"duplicates merged: {report.merged}", "rejected candidates:"]
    lines += [f"  {count:>5}  {reason}" for reason, count in report.rejected.most_common()]
    return "\n".join(lines)


def _load(path: Path, language: LanguageCode) -> list[Example]:
    dataset = yaml.safe_load(path.read_text(encoding="utf-8"))["dataset"]
    ctx = ProcessingContext(
        language=language,
        reference_time=datetime.fromisoformat(dataset["reference_time"].replace("Z", "+00:00")),
        timezone=dataset["reference_timezone"],
        locale="en_US" if language == "en" else "fr_FR",
    )
    return [(ctx, example) for example in dataset["examples"]]


def main(argv: Sequence[str] | None = None) -> int:
    from app.extraction.dictionary import StatusDictionary
    from app.extraction.duckling import DucklingExtractor
    from app.extraction.patterns import (
        EmailExtractor,
        PhoneExtractor,
        RatingExtractor,
        ReferenceExtractor,
    )
    from app.use_cases.loader import load_use_case
    from settings import get_settings

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1] if __doc__ else None)
    parser.add_argument("--split", choices=["eval", "train", "all"], default="eval")
    parser.add_argument("--language", choices=["en", "fr", "all"], default="all")
    parser.add_argument(
        "--duckling-url", help="defaults to DUCKLING_URL (.env uses the Docker name `duckling`)"
    )
    args = parser.parse_args(argv)

    settings = get_settings()
    duckling_url = args.duckling_url or settings.duckling_url
    use_case = load_use_case(settings.use_case_path)
    root = settings.use_case_path.parent
    status = next((d for d in use_case.entities if d.type == "status"), None)
    phone = next((d for d in use_case.entities if d.type == "phone"), None)
    region = getattr(phone.constraints, "default_region", None) if phone else None

    languages: list[LanguageCode] = ["en", "fr"] if args.language == "all" else [args.language]
    splits = ["eval", "train"] if args.split == "all" else [args.split]
    try:
        examples = [
            ex
            for lang in languages
            for split in splits
            for ex in _load(root / lang / f"{use_case.name}_{split}.yaml", lang)
        ]
    except FileNotFoundError as exc:
        print(f"Dataset file not found: {exc.filename}", file=sys.stderr)
        return 1

    status_extractors: list[EntityExtractor] = (
        [StatusDictionary(status.aliases or {}, status.allowed_values or [])] if status else []
    )
    with httpx.Client(timeout=settings.duckling_timeout_seconds) as client:
        extractors: list[EntityExtractor] = [
            ReferenceExtractor(),
            EmailExtractor(),
            PhoneExtractor(default_region=region or "MA"),
            RatingExtractor(),
            *status_extractors,
        ]
        duckling = DucklingExtractor(client, duckling_url)
        try:
            report = evaluate(examples, extractors, use_case.entities, then=[duckling])
        except ExternalServiceError as exc:
            print(
                f"Duckling is not reachable at {duckling_url} ({exc}).\n"
                "Start it with `docker compose up -d duckling`. When running on your machine "
                "rather than in Docker, use DUCKLING_URL=http://localhost:8000 "
                "(or --duckling-url http://localhost:8000).",
                file=sys.stderr,
            )
            return 1
    print(format_report(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
