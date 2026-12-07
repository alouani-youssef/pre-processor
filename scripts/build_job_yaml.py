#!/usr/bin/env python3
"""Convert the job JSON export into typed, annotation-preserving YAML files."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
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


def _canonical_text(value: str) -> str:
    return " ".join(value.casefold().split())


def _duplicate_groups(rows: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Group identical or near-identical postings so they cannot leak across splits."""
    import numpy as np
    from rapidfuzz import fuzz, process

    count = len(rows)
    parents = list(range(count))

    def find(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def union(left: int, right: int) -> None:
        root_left, root_right = find(left), find(right)
        if root_left != root_right:
            parents[max(root_left, root_right)] = min(root_left, root_right)

    keys: list[str] = []
    exact: dict[str, int] = {}
    for index, row in enumerate(rows):
        text = str(row["text"])
        title, _, description = text.partition(", description: ")
        key = _canonical_text(f"{title}\n{description[:300]}")
        keys.append(key)
        if key in exact:
            union(index, exact[key])
        else:
            exact[key] = index

    block_size = 256
    for block_start in range(0, count, block_size):
        block_end = min(count, block_start + block_size)
        scores = process.cdist(
            keys[block_start:block_end],
            keys,
            scorer=fuzz.token_set_ratio,
            score_cutoff=90,
            dtype=np.uint8,
            workers=-1,
        )
        for local_index, row_scores in enumerate(scores):
            left = block_start + local_index
            for right in np.flatnonzero(row_scores >= 90):
                right_index = int(right)
                if right_index > left:
                    union(left, right_index)

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for index, row in enumerate(rows):
        groups[find(index)].append(row)
    return list(groups.values())


def split_examples(
    examples: Sequence[dict[str, Any]], eval_fraction: float = 0.2
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deterministically split by language while keeping identical postings together."""
    if not 0 < eval_fraction < 1:
        raise ValueError("eval_fraction must be between 0 and 1")
    by_language: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for example in examples:
        by_language[str(example.get("_language", "en"))].append(example)

    train: list[dict[str, Any]] = []
    eval_: list[dict[str, Any]] = []
    for _language, rows in sorted(by_language.items()):
        group_rows = _duplicate_groups(rows)
        group_rows.sort(
            key=lambda group: hashlib.sha256(
                ("job-description-v1:" + min(str(row["id"]) for row in group)).encode()
            ).hexdigest()
        )
        target = round(len(rows) * eval_fraction)
        if len(group_rows) > 1:
            target = max(1, min(len(rows) - 1, target))
        eval_count = 0
        selected: set[int] = set()
        for index, group in enumerate(group_rows):
            current_error = abs(target - eval_count)
            next_error = abs(target - (eval_count + len(group)))
            if next_error < current_error or (not selected and eval_count < target):
                selected.add(index)
                eval_count += len(group)
        for index, group in enumerate(group_rows):
            (eval_ if index in selected else train).extend(group)

    train.sort(key=lambda item: str(item["id"]))
    eval_.sort(key=lambda item: str(item["id"]))
    return train, eval_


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
                if candidate.casefold() == "c" and after in {"+", "#"}:
                    cursor = start + 1
                    continue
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
                    if candidate.casefold() == "c" and after in {"+", "#"}:
                        cursor = start + 1
                        continue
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


def _shortest_mentions(
    text: str, quote_spans: list[tuple[int, int, str]], aliases: Sequence[str]
) -> list[tuple[int, int, str]]:
    matches: dict[tuple[int, int], tuple[int, int, str]] = {}
    for quote_start, quote_end, _ in quote_spans:
        evidence = text[quote_start:quote_end]
        for alias in aliases:
            pattern = rf"(?<![\w]){re.escape(alias)}(?![\w])"
            for match in re.finditer(pattern, evidence, re.IGNORECASE):
                start = quote_start + match.start()
                end = quote_start + match.end()
                matches[(start, end)] = (start, end, text[start:end])
    return sorted(matches.values(), key=lambda item: (item[0], item[1]))


def _place_mentions(
    text: str, opening: dict[str, Any], quote_spans: list[tuple[int, int, str]]
) -> list[tuple[int, int, str]]:
    aliases: set[str] = set()
    places = opening.get("places", [])
    if isinstance(places, list):
        for place in places:
            if isinstance(place, dict):
                aliases.update(
                    value for key in ("name", "city", "region", "country")
                    if isinstance((value := place.get(key)), str) and len(value) > 1
                )
    mentions = _shortest_mentions(text, quote_spans, sorted(aliases, key=len, reverse=True))
    if mentions:
        return mentions
    if quote_spans:
        return quote_spans
    return _shortest_mentions(
        text, [(0, len(text), text)], sorted(aliases, key=len, reverse=True)
    )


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
                r"(?<!\w)(?:(?:at least|minimum(?: of)?|more than|over|plus)\s+)?"
                r"(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|"
                r"un|une|deux|trois|quatre|cinq|six|sept|huit|neuf|dix)\s*\+?\s*"
                r"(?:years?|yrs?|ans?|années?|año?s?|anos?)(?!\w)",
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
    salary_pattern = re.compile(
        r"(?<!\w)(?:(?:USD|EUR|GBP|CAD|AUD|CHF|NZD|JPY|INR)\s*)?"
        r"(?:[$€£¥]\s*)?\d[\d,.]*(?:\s*[kKmM])?"
        r"(?:\s*(?:-|–|—|to|à)\s*(?:[$€£¥]\s*)?\d[\d,.]*(?:\s*[kKmM])?)?"
        r"(?:\s*(?:USD|EUR|GBP|CAD|AUD|CHF|NZD|JPY|INR))?"
        r"(?:\s*(?:/|per)\s*(?:hour|hr|month|year|annum|day|heure|mois|an|año))?"
        r"(?!\w)",
        re.IGNORECASE,
    )
    narrowed_salary: list[tuple[int, int, str]] = []
    for q_start, q_end, _ in salary_spans:
        for match in salary_pattern.finditer(text[q_start:q_end]):
            start, end = q_start + match.start(), q_start + match.end()
            narrowed_salary.append((start, end, text[start:end]))
    if narrowed_salary:
        salary_spans = narrowed_salary
    for span in salary_spans:
        entities.append(_entity("salary", span, salary_value))
    if salary_value is not None and not salary_spans:
        unaligned.append("salary")

    month_value = _slot_value(extracted, "contractMonths")
    month_record = _field_record(extracted, "contractMonths")
    month_spans = _quote_spans(text, month_record.get("quote") or "")
    if month_spans:
        compact_months: list[tuple[int, int, str]] = []
        for q_start, q_end, _ in month_spans:
            for match in re.finditer(
                r"(?<!\w)\d+\s*(?:months?|mos?|mois)(?!\w)",
                text[q_start:q_end],
                flags=re.IGNORECASE,
            ):
                start, end = q_start + match.start(), q_start + match.end()
                compact_months.append((start, end, text[start:end]))
        if compact_months:
            month_spans = compact_months
    if not month_spans and month_value is not None:
        month_spans = [
            (match.start(), match.end(), match.group())
            for match in re.finditer(
                rf"(?<!\w){re.escape(str(month_value))}\s*(?:months?|mos?|mois)(?!\w)",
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
        "en": ("English", "anglais", "inglés", "inglês", "Englisch", "Engels", "Inglese"),
        "fr": ("French", "Français", "française", "francés", "francês", "Französisch", "Frans"),
        "ar": ("Arabic", "arabe", "árabe", "Arabisch", "Arabisch"),
        "es": ("Spanish", "español", "espagnol", "Spanisch", "Spaans"),
        "de": ("German", "Deutsch", "allemand", "alemán", "alemão", "tedesco"),
        "it": ("Italian", "Italiano", "italien", "italiano"),
        "pt": ("Portuguese", "Português", "portugais", "portugués", "português"),
        "nl": ("Dutch", "Nederlands", "néerlandais", "neerlandés"),
        "pl": ("Polish", "polski", "polonais"),
        "sv": ("Swedish", "svenska", "suédois"),
        "no": ("Norwegian", "norsk", "norvégien"),
        "da": ("Danish", "dansk", "danois"),
        "fi": ("Finnish", "suomi", "finnois"),
        "cs": ("Czech", "čeština", "tchèque"),
        "ru": ("Russian", "русский", "russe"),
        "he": ("Hebrew", "עברית", "hébreu"),
        "tr": ("Turkish", "Türkçe", "turc"),
    }
    for language in language_values:
        if not isinstance(language, dict):
            continue
        code = str(language.get("lang", ""))
        quote = language.get("quote") or ""
        quote_spans = _quote_spans(text, quote)
        aliases = language_aliases.get(code, ())
        mention_spans = _shortest_mentions(text, quote_spans, aliases)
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
        quote_spans = _quote_spans(text, opening.get("quote") or "")
        spans = _place_mentions(text, opening, quote_spans)
        for span in spans:
            entities.append(_entity("openings", span, opening))
        if opening.get("quote") or opening.get("places"):
            if not spans:
                unaligned.append("openings")

    authorization_value = _slot_value(extracted, "workAuthorization")
    authorization_record = _field_record(extracted, "workAuthorization")
    authorization_spans = _quote_spans(text, authorization_record.get("quote") or "")
    authorization_terms = (
        r"right\s+to\s+work|authorized\s+to\s+work|authorised\s+to\s+work|"
        r"legally\s+eligible\s+to\s+work|work\s+permit|visa\s+sponsorship|"
        r"citizenship|sponsorship|droit\s+de\s+travailler|autorisé(?:e)?\s+à\s+travailler|"
        r"autorisation\s+de\s+travail|permis\s+de\s+travail|visa"
    )
    targeted_authorization: list[tuple[int, int, str]] = []
    for q_start, q_end, _ in authorization_spans:
        for match in re.finditer(authorization_terms, text[q_start:q_end], re.IGNORECASE):
            start, end = q_start + match.start(), q_start + match.end()
            targeted_authorization.append((start, end, text[start:end]))
    if targeted_authorization:
        authorization_spans = targeted_authorization
    for span in authorization_spans:
        entities.append(
            _entity("work_authorization", span, authorization_value)
        )
    if authorization_value not in (None, {}, []) and not authorization_spans:
        unaligned.append("workAuthorization")

    entities.sort(key=lambda entity: (entity["start"], entity["end"], entity["type"]))
    return entities, unaligned


def _resolve_span_overlaps(
    annotations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], Counter[str]]:
    """Keep the most specific non-overlapping span annotations in each document."""
    priority = {
        "salary": 100,
        "years_required": 95,
        "work_authorization": 90,
        "openings": 85,
        "contract_months": 80,
        "required_languages": 75,
        "technologies": 70,
    }
    spans = [item for item in annotations if "start" in item]

    def rank(item: dict[str, Any]) -> tuple[int, int, int, int, str]:
        length = item["end"] - item["start"]
        # A longer technology name is more informative; other evidence should be minimal.
        size_rank = -length if item["type"] == "technologies" else length
        return (
            -priority.get(item["type"], 0),
            size_rank,
            item["start"],
            -item["end"],
            item["type"],
        )

    accepted: list[dict[str, Any]] = []
    dropped: Counter[str] = Counter()
    for candidate in sorted(spans, key=rank):
        if any(
            candidate["start"] < kept["end"] and kept["start"] < candidate["end"]
            for kept in accepted
        ):
            dropped[candidate["type"]] += 1
        else:
            accepted.append(candidate)
    return sorted(accepted, key=lambda item: (item["start"], item["end"], item["type"])), dropped


def convert_export(
    document: dict[str, Any],
    limit: int | None = None,
    split: str = "review",
    sample_ids: Sequence[str] | None = None,
    language: str = "en",
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Counter[str]]]:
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
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    role_values = set(ROLE_VALUES)
    aligned_counts: Counter[str] = Counter()
    unaligned_counts: Counter[str] = Counter()
    overlap_counts: Counter[str] = Counter()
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
        payload = raw.get("payload") if isinstance(raw, dict) else {}
        payload = payload if isinstance(payload, dict) else {}
        title = normalized.get("title") or payload.get("title")
        text = normalized.get("descriptionText") or payload.get("descriptionText")
        if not isinstance(title, str) or not isinstance(text, str):
            raise ValueError(f"{job_id}: title and descriptionText must be strings")
        normalized_text = LiteralString(f"title: {title}, description: {text}")
        skill_entities, unaligned_skills = _skill_entities(normalized_text, extracted)
        evidence_entities, unaligned_fields = _evidence_entities(normalized_text, extracted)
        unaligned_counts.update("technologies" for _ in unaligned_skills)
        unaligned_counts.update(unaligned_fields)
        entities, dropped = _resolve_span_overlaps([*skill_entities, *evidence_entities])
        overlap_counts.update(dropped)
        aligned_counts.update(entity["type"] for entity in entities)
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
                "yes"
                if is_software_role is True
                else "no"
                if is_software_role is False
                else "unstated"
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
        "languages": ["en", "fr"],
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
                "description": "Verbatim experience-duration evidence with a normalized range.",
            },
            {
                "name": "openings",
                "type": "text",
                "description": "Verbatim place evidence with normalized location details.",
            },
            {
                "name": "salary",
                "type": "text",
                "description": "Verbatim compensation evidence with a normalized range.",
            },
            {
                "name": "contract_months",
                "type": "text",
                "description": "Verbatim fixed-term duration with the month count normalized.",
            },
            {
                "name": "required_languages",
                "type": "text",
                "description": "Verbatim language mention with normalized code and proficiency.",
            },
            {
                "name": "work_authorization",
                "type": "text",
                "description": "Verbatim authorization evidence with normalized requirements.",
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
                "allowed_values": [
                    "junior", "mid", "senior", "staff", "principal", "lead", "unstated"
                ],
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
                "allowed_values": [
                    "agency", "contractor", "employee", "eor", "per_task", "unstated"
                ],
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
            "language": language,
            "kind": "document",
            "domain": "job_description",
            "entity_schema": {"name": "job_description", "version": 1},
            "reference_date": "2026-12-04",
            "reference_timezone": "Africa/Casablanca",
            "reference_time": "2026-12-04T08:00:00Z",
            "examples": dataset_jobs,
        }
    }
    return definition, dataset, {
        "aligned": aligned_counts,
        "unaligned": unaligned_counts,
        "overlaps_dropped": overlap_counts,
    }


def _write_yaml(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = output.name
            yaml.dump(
                value,
                output,
                Dumper=JobDumper,
                sort_keys=False,
                allow_unicode=True,
                width=100,
            )
            output.write("\n")
        os.replace(temporary, path)
        os.chmod(path, 0o644)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)


def _load_language_detector() -> Any:
    import sys

    source_dir = str(ROOT_DIR / "src")
    if source_dir not in sys.path:
        sys.path.insert(0, source_dir)
    from app.language.detection import FastTextDetector

    return FastTextDetector(ROOT_DIR / "models" / "lid.176.ftz")


def _sample_text(sample: dict[str, Any]) -> str:
    normalized = sample.get("normalized") or {}
    raw = sample.get("raw") or {}
    payload = raw.get("payload") if isinstance(raw, dict) else {}
    payload = payload if isinstance(payload, dict) else {}
    title = normalized.get("title") or payload.get("title") or ""
    description = normalized.get("descriptionText") or payload.get("descriptionText") or ""
    return f"{title}\n{description}"


def _filter_supported_languages(
    samples: Sequence[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, str], Counter[str]]:
    detector = _load_language_detector()
    kept: list[dict[str, Any]] = []
    languages_by_id: dict[str, str] = {}
    skipped: Counter[str] = Counter()
    for sample in samples:
        metadata = sample.get("metadata") or {}
        job_id = str(metadata.get("jobId", ""))
        result = detector.detect(_sample_text(sample))
        if result.status == "detected" and result.language in {"en", "fr"}:
            kept.append(sample)
            languages_by_id[job_id] = result.language
        else:
            code = result.candidates[0].code if result.candidates else "unknown"
            skipped[f"{result.status}:{code}"] += 1
    return kept, languages_by_id, skipped


def _write_train_eval(
    dataset: dict[str, Any],
    languages_by_id: dict[str, str],
    output_dir: Path,
    eval_fraction: float,
) -> tuple[dict[str, int], dict[str, int]]:
    examples = dataset["dataset"]["examples"]
    for example in examples:
        example["_language"] = languages_by_id[str(example["id"])]
    train_rows, eval_rows = split_examples(examples, eval_fraction)
    counts: dict[str, int] = {}
    for split_name, rows in (("train", train_rows), ("eval", eval_rows)):
        for language in ("en", "fr"):
            lang_rows = [
                {key: value for key, value in row.items() if key != "_language"}
                for row in rows
                if row["_language"] == language
            ]
            header = dict(dataset["dataset"])
            header.update(
                name=f"job_description_{split_name}",
                language=language,
                examples=lang_rows,
            )
            _write_yaml(
                output_dir / language / f"{split_name}.yaml", {"dataset": header}
            )
            counts[f"{language}_{split_name}"] = len(lang_rows)
    return counts, {
        "train": len(train_rows),
        "eval": len(eval_rows),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT,
        help="JSON export from export_job_dataset.py",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit", type=int, help="Write only the first N jobs to N_jobs.yaml")
    parser.add_argument(
        "--split",
        choices=("review", "train", "eval", "both"),
        default="review",
        help="Write a review file, a selected split, or deterministic en/fr train and eval splits",
    )
    parser.add_argument(
        "--eval-fraction",
        type=float,
        default=0.2,
        help="Evaluation share for --split both (default: 0.2)",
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
    if args.split == "both" and (args.ids or args.limit is not None):
        raise SystemExit("--split both uses the complete export; do not pass --ids or --limit")
    if args.split == "both":
        samples = document.get("samples")
        if not isinstance(samples, list):
            raise SystemExit("input export must contain a samples list")
        supported, languages_by_id, skipped = _filter_supported_languages(samples)
        filtered = {**document, "samples": supported}
        definition, dataset, report = convert_export(filtered, split="train")
        _write_yaml(args.output_dir / "def.yaml", definition)
        per_split, totals = _write_train_eval(
            dataset, languages_by_id, args.output_dir, args.eval_fraction
        )
        print(
            f"Generated train/eval from {len(supported)} supported-language jobs: "
            f"train={totals['train']}, eval={totals['eval']} ({per_split})"
        )
        if skipped:
            print(f"Skipped unsupported or uncertain languages: {dict(sorted(skipped.items()))}")
        if report["unaligned"]:
            print(f"Unaligned extracted evidence by field: {dict(report['unaligned'])}")
        if report["overlaps_dropped"]:
            print(f"Overlapping spans omitted by priority: {dict(report['overlaps_dropped'])}")
        return
    definition, dataset, _ = convert_export(document, args.limit, args.split, args.ids)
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
