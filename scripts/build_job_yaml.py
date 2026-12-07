#!/usr/bin/env python3
"""Convert the job JSON export into typed, annotation-preserving YAML files."""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_INPUT = SCRIPT_DIR / "content.json"
DEFAULT_OUTPUT_DIR = SCRIPT_DIR / "job_data"
ROLE_VALUES = {
    "ai_engineer",
    "ai_training",
    "backend_engineer",
    "cloud_engineer",
    "data_engineer",
    "devops_engineer",
    "devrel",
    "embedded_engineer",
    "engineering_manager",
    "frontend_engineer",
    "fullstack_engineer",
    "ml_engineer",
    "mobile_engineer",
    "other",
    "platform_engineer",
    "qa_engineer",
    "qa_manual",
    "security_engineer",
    "seo_marketing_web",
    "site_reliability_engineer",
    "software_architect",
    "support",
    "tech_lead",
    "ux_engineering",
}


class LiteralString(str):
    """A string emitted as a YAML literal block, useful for job descriptions."""


class JobDumper(yaml.SafeDumper):
    pass


def _literal_string(dumper: yaml.Dumper, value: LiteralString) -> yaml.ScalarNode:
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style="|")


JobDumper.add_representer(LiteralString, _literal_string)


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _slot_value(extracted: dict[str, Any], name: str) -> Any:
    item = extracted.get(name)
    if isinstance(item, dict) and "value" in item:
        return item["value"]
    return item


def _schema_slots(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    slots: dict[str, dict[str, Any]] = {
        "role": {
            "type": "role_kind",
            "value_type": "string",
            "source": "extracted.position.value.roleKind",
        },
        "seniority": {
            "type": "seniority",
            "value_type": "string",
            "source": "extracted.seniority.value",
        },
    }
    for field in schema.get("fields", []):
        if not isinstance(field, dict):
            continue
        name = field.get("name")
        if not isinstance(name, str) or name in {"position", "models"}:
            continue
        if name == "seniority":
            if field.get("allowedValues"):
                slots["seniority"]["allowed_values"] = field["allowedValues"]
            continue
        slot_name = _snake(name)
        definition: dict[str, Any] = {
            "type": slot_name,
            "value_type": field.get("type", "any"),
            "source": f"extracted.{name}.value",
        }
        if field.get("allowedValues"):
            definition["allowed_values"] = field["allowedValues"]
        if field.get("description"):
            definition["description"] = field["description"]
        slots[slot_name] = definition
    return slots


def _labels(
    extracted: dict[str, Any], definitions: dict[str, dict[str, Any]]
) -> dict[str, dict[str, Any]]:
    labels: dict[str, dict[str, Any]] = {}
    position = extracted.get("position")
    role_value = position.get("value", {}).get("roleKind") if isinstance(position, dict) else None
    if role_value is not None:
        labels["role"] = {"type": definitions["role"]["type"], "value": role_value}
    for key, definition in definitions.items():
        if key == "role":
            continue
        source_name = key if key == "seniority" else next(
            (name for name in extracted if _snake(name) == key), None
        )
        if source_name is None:
            continue
        value = _slot_value(extracted, source_name)
        labels[key] = {"type": definition["type"], "value": value}
    return labels


def _skill_entities(text: str, extracted: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Align extracted skill requirements to exact mentions in the normalized document text."""
    tech_stack = extracted.get("techStack") or extracted.get("tech_stack") or {}
    if isinstance(tech_stack, dict) and isinstance(tech_stack.get("value"), dict):
        tech_stack = tech_stack["value"]
    requirements = tech_stack.get("requirements", []) if isinstance(tech_stack, dict) else []
    entities: list[dict[str, Any]] = []
    unaligned: list[str] = []
    seen: set[tuple[int, int]] = set()

    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue
        technology = requirement.get("technology") or {}
        if not isinstance(technology, dict):
            continue
        name = technology.get("text")
        if not isinstance(name, str) or not name:
            continue
        quote = requirement.get("quote") or ""
        search_start = text.casefold().find(quote.casefold()) if quote else -1
        search_end = search_start + len(quote) if search_start >= 0 else len(text)
        candidates = [name]
        candidates.extend(
            {
                "sonarqube": ["Sonar"],
                "event-driven architecture": ["event-driven", "event driven"],
                "agentic ai": ["AI Building", "agentic", "IA agentique"],
            }.get(name.casefold(), [])
        )
        matches: list[tuple[int, int, str]] = []
        for candidate in candidates:
            folded_text = text.casefold()
            folded_candidate = candidate.casefold()
            cursor = max(search_start, 0)
            while cursor < search_end:
                start = folded_text.find(folded_candidate, cursor, search_end)
                if start < 0:
                    break
                end = start + len(candidate)
                before = text[start - 1] if start else ""
                after = text[end] if end < len(text) else ""
                if not (before.isalnum() or before == "_") and not (
                    after.isalnum() or after == "_"
                ):
                    matches.append((start, end, text[start:end]))
                cursor = start + 1
        if not matches and search_start >= 0:
            # A quote may be paraphrased or stale. Try a literal technology mention in the
            # full document, but never synthesize a span from a normalized value.
            for candidate in candidates:
                folded_text = text.casefold()
                folded_candidate = candidate.casefold()
                cursor = 0
                while True:
                    start = folded_text.find(folded_candidate, cursor)
                    if start < 0:
                        break
                    end = start + len(candidate)
                    before = text[start - 1] if start else ""
                    after = text[end] if end < len(text) else ""
                    if not (before.isalnum() or before == "_") and not (
                        after.isalnum() or after == "_"
                    ):
                        matches.append((start, end, text[start:end]))
                    cursor = start + 1
        if not matches:
            unaligned.append(name)
            continue
        code = technology.get("code")
        for start, end, value in matches:
            if (start, end) in seen:
                continue
            seen.add((start, end))
            entity: dict[str, Any] = {
                "type": "technologies",
                "start": start,
                "end": end,
                "value": value,
                "normalized": {
                    "code": code if isinstance(code, str) else None,
                    "kind": requirement.get("kind"),
                    "group": requirement.get("group"),
                    "years": requirement.get("years"),
                },
            }
            entities.append(entity)

    entities.sort(key=lambda entity: (entity["start"], entity["end"]))
    return entities, unaligned


def _quote_spans(text: str, quote: str) -> list[tuple[int, int, str]]:
    if not quote.strip():
        return []
    pattern = r"\s+".join(re.escape(part) for part in quote.split())
    return [
        (match.start(), match.end(), match.group())
        for match in re.finditer(pattern, text, flags=re.IGNORECASE)
    ]


def _entity(
    kind: str, span: tuple[int, int, str], normalized: Any
) -> dict[str, Any]:
    start, end, value = span
    entity: dict[str, Any] = {
        "type": kind,
        "start": start,
        "end": end,
        "value": value,
    }
    if normalized is not None:
        entity["normalized"] = normalized
    return entity


def _field_record(extracted: dict[str, Any], name: str) -> dict[str, Any]:
    record = extracted.get(name) or {}
    return record if isinstance(record, dict) else {}


def _evidence_entities(
    text: str, extracted: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    """Annotate exact evidence spans for non-technology extraction fields."""
    entities: list[dict[str, Any]] = []
    unaligned: list[str] = []

    range_value = _slot_value(extracted, "yearsRequired")
    range_record = _field_record(extracted, "yearsRequired")
    range_quote = range_record.get("quote") or ""
    range_matches = _quote_spans(text, range_quote)
    if range_matches:
        # Prefer the smallest explicit years expression inside the extractor's evidence quote.
        selected: list[tuple[int, int, str]] = []
        for quote_start, quote_end, _ in range_matches:
            quote_text = text[quote_start:quote_end]
            for match in re.finditer(
                r"(?<!\w)(?:at least\s+|minimum of\s+|minimum\s+|more than\s+)?\d+\s*\+?\s*(?:years?|yrs?)(?!\w)",
                quote_text,
                flags=re.IGNORECASE,
            ):
                start = quote_start + match.start()
                end = quote_start + match.end()
                selected.append((start, end, text[start:end]))
        for span in selected or range_matches:
            entities.append(_entity("years_required", span, range_value))
    elif range_value is not None:
        unaligned.append("yearsRequired")

    salary_value = _slot_value(extracted, "salary")
    salary_record = _field_record(extracted, "salary")
    salary_quote = salary_record.get("quote") or ""
    salary_spans = _quote_spans(text, salary_quote)
    for span in salary_spans:
        entities.append(_entity("salary", span, salary_value))
    if salary_value is not None and not salary_spans:
        unaligned.append("salary")

    month_value = _slot_value(extracted, "contractMonths")
    month_record = _field_record(extracted, "contractMonths")
    month_spans = _quote_spans(text, month_record.get("quote") or "")
    if not month_spans and month_value is not None:
        month_spans = [
            (match.start(), match.end(), match.group())
            for match in re.finditer(
                rf"(?<!\w){re.escape(str(month_value))}\s*(?:months?|mos?)(?!\w)",
                text,
                flags=re.IGNORECASE,
            )
        ]
    for span in month_spans:
        entities.append(_entity("contract_months", span, month_value))
    if month_value is not None and not month_spans:
        unaligned.append("contractMonths")

    language_values = _slot_value(extracted, "requiredLanguages") or []
    language_aliases = {
        "en": ("English", "anglais", "anglaise"),
        "fr": ("French", "Français", "français", "française"),
        "ar": ("Arabic", "Arabic", "arabe"),
        "es": ("Spanish", "español", "espagnol"),
        "de": ("German", "Deutsch", "allemand"),
        "it": ("Italian", "Italiano", "italien"),
        "pt": ("Portuguese", "Português", "portugais"),
    }
    for language in language_values:
        if not isinstance(language, dict):
            continue
        code = str(language.get("lang", ""))
        quote = language.get("quote") or ""
        quote_spans = _quote_spans(text, quote)
        mention_spans: list[tuple[int, int, str]] = []
        aliases = language_aliases.get(code, ())
        for quote_span in quote_spans:
            q_start, q_end, _ = quote_span
            evidence = text[q_start:q_end]
            for alias in aliases:
                for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", evidence, re.IGNORECASE):
                    start = q_start + match.start()
                    end = q_start + match.end()
                    mention_spans.append((start, end, text[start:end]))
        for span in mention_spans or quote_spans:
            entities.append(
                _entity(
                    "required_languages",
                    span,
                    {"lang": code, "level": language.get("level")},
                )
            )
        if not quote_spans:
            unaligned.append(f"requiredLanguages:{code}")

    openings = _slot_value(extracted, "openings") or []
    for opening in openings:
        if not isinstance(opening, dict):
            continue
        spans = _quote_spans(text, opening.get("quote") or "")
        if not spans:
            for place in opening.get("places", []):
                if not isinstance(place, dict):
                    continue
                names = [place.get(k) for k in ("name", "city", "region", "country")]
                for name in filter(lambda item: isinstance(item, str), names):
                    spans.extend(_quote_spans(text, name))
        for span in spans:
            entities.append(_entity("openings", span, opening))
        if opening.get("quote") or opening.get("places"):
            if not spans:
                unaligned.append("openings")

    authorization_value = _slot_value(extracted, "workAuthorization")
    authorization_record = _field_record(extracted, "workAuthorization")
    authorization_spans = _quote_spans(text, authorization_record.get("quote") or "")
    for span in authorization_spans:
        entities.append(
            _entity("work_authorization", span, authorization_value)
        )
    if authorization_value not in (None, {}, []) and not authorization_spans:
        unaligned.append("workAuthorization")

    entities.sort(key=lambda entity: (entity["start"], entity["end"], entity["type"]))
    return entities, unaligned


def convert_export(
    document: dict[str, Any],
    limit: int | None = None,
    split: str = "review",
    sample_ids: Sequence[str] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return slot definitions and job records from an exporter document."""
    samples = document.get("samples")
    if not isinstance(samples, list):
        raise ValueError("input export must contain a samples list")
    if limit is not None and limit < 1:
        raise ValueError("limit must be positive")
    if sample_ids:
        samples_by_id = {
            str((sample.get("metadata") or {}).get("jobId")): sample
            for sample in samples
            if isinstance(sample, dict)
        }
        missing = [sample_id for sample_id in sample_ids if sample_id not in samples_by_id]
        if missing:
            raise ValueError(f"sample ids not found in export: {', '.join(missing)}")
        samples = [samples_by_id[sample_id] for sample_id in sample_ids]
    schema = next(
        (sample.get("schema") for sample in samples if isinstance(sample, dict) and sample.get("schema")),
        {"version": 4, "fields": []},
    )
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    role_values = set(ROLE_VALUES)
    for index, sample in enumerate(samples):
        if not isinstance(sample, dict):
            raise ValueError(f"sample {index} must be a mapping")
        metadata = sample.get("metadata") or {}
        normalized = sample.get("normalized") or {}
        raw = sample.get("raw") or {}
        extracted = sample.get("extracted") or {}
        position = extracted.get("position")
        position_value = position.get("value") if isinstance(position, dict) else None
        role_value = position_value.get("roleKind") if isinstance(position_value, dict) else None
        if isinstance(role_value, str):
            role_values.add(role_value)
        job_id = metadata.get("jobId")
        if not job_id:
            raise ValueError(f"sample {index} is missing metadata.jobId")
        job_id = str(job_id)
        if job_id in seen:
            raise ValueError(f"duplicate job id: {job_id}")
        seen.add(job_id)
        title = normalized.get("title") or raw.get("payload", {}).get("title")
        text = normalized.get("descriptionText") or raw.get("payload", {}).get("descriptionText")
        if not isinstance(title, str) or not isinstance(text, str):
            raise ValueError(f"{job_id}: title and descriptionText must be strings")
        normalized_text = LiteralString(f"title: {title}, description: {text}")
        skill_entities, unaligned_skills = _skill_entities(normalized_text, extracted)
        evidence_entities, unaligned_fields = _evidence_entities(normalized_text, extracted)
        entities = sorted(
            [*skill_entities, *evidence_entities],
            key=lambda entity: (entity["start"], entity["end"], entity["type"]),
        )
        authorization = _slot_value(extracted, "workAuthorization")
        sponsorship = (
            authorization.get("sponsorship", "unstated")
            if isinstance(authorization, dict)
            else "unstated"
        )
        is_software_role = _slot_value(extracted, "isSoftwareEngineeringRole")
        training_labels = {
            "role_kind": role_value or "other",
            "seniority": _slot_value(extracted, "seniority") or "unstated",
            "sponsorship": sponsorship or "unstated",
            "is_software_engineering_role": (
                "yes" if is_software_role is True else "no" if is_software_role is False else "unstated"
            ),
            "arrangement": _slot_value(extracted, "arrangement") or "unstated",
            "contract_type": _slot_value(extracted, "contractType") or "unstated",
            "engagement": _slot_value(extracted, "engagement") or "unstated",
        }
        annotations = [
            {"type": name, "value": str(value)}
            for name, value in training_labels.items()
        ]
        annotations.extend(entities)
        jobs.append(
            {
                "id": job_id,
                "text": normalized_text,
                "intent": "job.posting",
                "entities": annotations,
            }
        )
    definition = {
        "name": "job_description",
        "version": 1,
        "languages": ["en"],
        "intents": [{"name": "job.posting", "description": "A job posting."}],
        "entities": [
            {
                "name": "technologies",
                "type": "text",
                "description": "A verbatim technology or skill mention in the posting.",
            },
            {
                "name": "years_required",
                "type": "text",
                "description": "Verbatim experience-duration evidence; normalized range is in attributes.",
            },
            {
                "name": "openings",
                "type": "text",
                "description": "Verbatim opening-location evidence with place and timezone details in attributes.",
            },
            {
                "name": "salary",
                "type": "text",
                "description": "Verbatim compensation evidence with normalized range in attributes.",
            },
            {
                "name": "contract_months",
                "type": "text",
                "description": "Verbatim fixed-term duration with the month count in attributes.",
            },
            {
                "name": "required_languages",
                "type": "text",
                "description": "Verbatim language requirement with language and proficiency in attributes.",
            },
            {
                "name": "work_authorization",
                "type": "text",
                "description": "Verbatim authorization or sponsorship evidence with normalized requirements in attributes.",
            },
        ],
        # Document datasets use the same segment configuration convention as the
        # other document use cases, even when a particular example has no segments.
        "segments": {
            "splitter": "lines",
            "labels": [
                "about", "responsibilities", "req_main", "req_must", "req_nice",
                "benefits", "location", "compensation", "apply", "noise",
            ],
        },
        "labels": [
            {
                "name": "role_kind",
                "allowed_values": sorted(role_values | {"other"}),
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
            },
            {
                "name": "seniority",
                "allowed_values": ["junior", "mid", "senior", "staff", "principal", "lead", "unstated"],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
            {
                "name": "sponsorship",
                "allowed_values": ["yes", "no", "unstated"],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
            {
                "name": "is_software_engineering_role",
                "allowed_values": ["yes", "no", "unstated"],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
            {
                "name": "arrangement",
                "allowed_values": ["remote", "hybrid", "onsite", "unstated"],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
            {
                "name": "contract_type",
                "allowed_values": [
                    "agency", "contract", "contractor", "employee", "eor", "freelance",
                    "full_time", "internship", "part_time", "per_task", "temporary", "unstated",
                ],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
            {
                "name": "engagement",
                "allowed_values": ["agency", "contractor", "employee", "eor", "per_task", "unstated"],
                "applies_to": ["job.posting"],
                "input": {"fields": ["text"]},
                "unstated": "unstated",
            },
        ],
        "slots": {
            "job.posting": [
                {"name": "role_kind", "accepted_labels": ["role_kind"]},
                {"name": "seniority", "accepted_labels": ["seniority"]},
                {"name": "sponsorship", "accepted_labels": ["sponsorship"]},
                {
                    "name": "is_software_engineering_role",
                    "accepted_labels": ["is_software_engineering_role"],
                },
                {"name": "arrangement", "accepted_labels": ["arrangement"]},
                {"name": "contract_type", "accepted_labels": ["contract_type"]},
                {"name": "engagement", "accepted_labels": ["engagement"]},
                {"name": "years_required", "accepted_entities": ["years_required"]},
                {"name": "openings", "accepted_entities": ["openings"]},
                {"name": "contract_months", "accepted_entities": ["contract_months"]},
                {"name": "salary", "accepted_entities": ["salary"]},
                {"name": "technologies", "accepted_entities": ["technologies"]},
                {"name": "required_languages", "accepted_entities": ["required_languages"]},
                {"name": "work_authorization", "accepted_entities": ["work_authorization"]},
            ]
        },
    }
    dataset_jobs = jobs[:limit] if limit is not None else jobs
    dataset = {
        "dataset": {
            "name": (
                f"job_description_{split}"
                if split in {"train", "eval"}
                else "job_description_train" if limit is None else f"job_description_{limit}_jobs"
            ),
            "version": "1.0",
            "language": "en",
            "kind": "document",
            "domain": "job_description",
            "entity_schema": {"name": "job_description", "version": 1},
            "reference_date": "2026-12-03",
            "reference_timezone": "Africa/Casablanca",
            "reference_time": "2026-12-03T08:00:00Z",
            "examples": dataset_jobs,
        }
    }
    return definition, dataset


def _write_yaml(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = output.name
            yaml.dump(value, output, Dumper=JobDumper, sort_keys=False, allow_unicode=True, width=100)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="JSON export from export_job_dataset.py")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit", type=int, help="Write only the first N jobs to N_jobs.yaml")
    parser.add_argument(
        "--split",
        choices=("review", "train", "eval"),
        default="review",
        help="Write a review file or a training/evaluation dataset under en/",
    )
    parser.add_argument(
        "--ids",
        nargs="+",
        help="Select explicit job ids (mutually exclusive with --limit)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    document = json.loads(args.input.read_text(encoding="utf-8"))
    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be positive")
    if args.ids and args.limit is not None:
        raise SystemExit("--ids and --limit cannot be used together")
    definition, dataset = convert_export(document, args.limit, args.split, args.ids)
    _write_yaml(args.output_dir / "def.yaml", definition)
    if args.split in {"train", "eval"}:
        dataset_path = args.output_dir / "en" / f"{args.split}.yaml"
    else:
        jobs_name = f"{args.limit}_jobs.yaml" if args.limit is not None else "jobs.yaml"
        dataset_path = args.output_dir / jobs_name
    _write_yaml(dataset_path, dataset)
    print(f"Wrote {len(dataset['dataset']['examples'])} jobs to {args.output_dir}")


if __name__ == "__main__":
    main()
