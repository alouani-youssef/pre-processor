"""Acceptance (design 3b).

Recall: annotated spans are found at their exact offsets in >= 95% per type (status, which
is annotated as a label, by value and surface word). Precision: extracted entities that no
annotation covers stay under a ceiling per type (status words also occur in other senses,
"my flight is cancelled"; context resolves those later).
"""

from collections import Counter
from pathlib import Path

import yaml
from extraction_ctx import make_ctx

from app.core.contracts import LanguageCode
from app.core.interfaces import EntityExtractor
from app.extraction.dictionary import StatusDictionary
from app.extraction.patterns import (
    EmailExtractor,
    PhoneExtractor,
    RatingExtractor,
    ReferenceExtractor,
)
from app.use_cases.loader import load_use_case

ROOT = Path(__file__).resolve().parents[3]
SPAN_TYPE = {
    "booking_reference": "reference",
    "email": "email",
    "phone": "phone",
    "feedback_rating": "rating",
    "stated_rating": "rating",
    "reservation_status": "status",
}


def test_annotated_spans_are_found() -> None:
    use_case = load_use_case(ROOT / "use_cases/reservation_management.yaml")
    status = next(e for e in use_case.entities if e.type == "status")
    extractors: list[EntityExtractor] = [
        ReferenceExtractor(),
        EmailExtractor(),
        PhoneExtractor(),
        RatingExtractor(),
        StatusDictionary(status.aliases or {}, status.allowed_values or []),
    ]
    total: Counter[str] = Counter()
    hit: Counter[str] = Counter()
    extracted: Counter[str] = Counter()
    unannotated: Counter[str] = Counter()
    misses: list[str] = []
    languages: tuple[LanguageCode, ...] = ("en", "fr")
    for lang in languages:
        ctx = make_ctx(lang)
        for split in ("train", "eval"):
            path = ROOT / f"use_cases/{lang}/reservation_management_{split}.yaml"
            for example in yaml.safe_load(path.read_text())["dataset"]["examples"]:
                annotations = [s for s in example.get("entities") or [] if s["type"] in SPAN_TYPE]
                if not annotations:
                    continue
                entities = [e for x in extractors for e in x.extract(example["text"], ctx)]
                found = {(e.type, e.start, e.end) for e in entities}
                statuses = {(e.value, e.raw.casefold()) for e in entities if e.type == "status"}
                # Any annotated span counts: a changed email is annotated as `new_value`.
                spans = [(s["start"], s["end"]) for s in example["entities"] if "start" in s]
                labels = {s.get("normalized") for s in annotations if "start" not in s}
                for e in entities:
                    extracted[e.type] += 1
                    if e.type == "status":
                        unannotated[e.type] += e.value not in labels
                    else:
                        unannotated[e.type] += not any(a < e.end and e.start < b for a, b in spans)
                for s in annotations:
                    if "start" not in s:  # status is annotated as a label: check the value
                        total["status"] += 1
                        if (s.get("normalized"), s["value"].casefold()) in statuses:
                            hit["status"] += 1
                        else:
                            misses.append(f"{lang} {example['id']} status {s['value']!r}")
                        continue
                    if s["type"] == "phone" and sum(c.isdigit() for c in s["value"]) < 7:
                        continue  # known annotation errors, e.g. phone "7"
                    kind = SPAN_TYPE[s["type"]]
                    total[kind] += 1
                    if (kind, s["start"], s["end"]) in found:
                        hit[kind] += 1
                    else:
                        misses.append(f"{lang} {example['id']} {kind} {s['value']!r}")
    rates = {k: hit[k] / total[k] for k in total}
    assert all(rate >= 0.95 for rate in rates.values()), (rates, misses[:40])
    ceilings = {"reference": 0.01, "email": 0.01, "phone": 0.01, "rating": 0.02, "status": 0.20}
    noise = {k: unannotated[k] / extracted[k] for k in extracted}
    assert all(noise[k] <= ceilings[k] for k in noise), noise
