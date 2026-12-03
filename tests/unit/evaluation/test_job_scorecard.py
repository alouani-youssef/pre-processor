from typing import Any

from app.documents import DocSegment
from app.evaluation.jobs import score_jobs, score_labels, score_segments

EMPTY: dict[str, Any] = {
    "openings": [],
    "roleKind": "other",
    "seniority": "unstated",
    "yearsRequired": None,
    "contractMonths": None,
    "requirements": [],
    "groups": [],
    "requiredLanguages": [],
    "sponsorship": "unstated",
    "salary": None,
}


def _job(**over: Any) -> dict[str, Any]:
    return {**EMPTY, **over}


def _req(
    code: str | None, kind: str | None = "must", text: str = "x", group: str | None = None
) -> dict[str, Any]:
    return {"text": text, "code": code, "kind": kind, "group": group}


def test_abstain_lowers_coverage_not_precision() -> None:
    s = score_labels(["senior", "mid"], ["senior", None])
    assert (s["precision"], s["coverage"], s["accuracy"]) == (1.0, 0.5, 0.5)


def test_wrong_label_lowers_precision() -> None:
    assert score_labels(["senior", "mid"], ["mid", "mid"])["precision"] == 0.5


def test_unseen_class_in_support() -> None:
    s = score_labels(["devrel"], [None])
    assert s["per_class"]["devrel"]["support"] == 1
    assert s["macro_f1"] == 0.0


def test_requirement_codes_and_kind() -> None:
    gold = [_job(requirements=[_req("nodejs", "must"), _req("sql", "nice")])]
    pred = [_job(requirements=[_req("nodejs", "must"), _req("aws", None)])]
    r = score_jobs(gold, pred)["requirements"]
    assert (r["codes"]["precision"], r["codes"]["recall"]) == (0.5, 0.5)
    assert (r["kind"]["precision"], r["kind"]["coverage"]) == (1.0, 1.0)


def test_uncoded_excluded_from_codes() -> None:
    gold = [_job(requirements=[_req("nodejs"), _req(None, text="Kafka")])]
    pred = [_job(requirements=[_req("nodejs")])]
    r = score_jobs(gold, pred)["requirements"]
    assert (r["codes"]["precision"], r["codes"]["recall"]) == (1.0, 1.0)
    assert r["uncoded_recall"] == 0.0


def test_empty_gold_counts_false_positives() -> None:
    gold = [_job()]
    pred = [_job(requirements=[_req("go")], yearsRequired={"min": 3, "max": None})]
    s = score_jobs(gold, pred)
    assert s["requirements"]["codes"]["precision"] == 0.0
    assert (s["years"]["precision"], s["years"]["recall"]) == (0.0, 0.0)


def test_years_and_salary_exact() -> None:
    salary = {"min": 100, "max": 150, "currency": "USD", "period": "year"}
    gold = [_job(yearsRequired={"min": 5, "max": None}, salary=salary)]
    pred = [_job(yearsRequired={"min": 5, "max": None}, salary={**salary, "period": "month"})]
    s = score_jobs(gold, pred)
    assert s["years"]["precision"] == 1.0
    assert (s["salary"]["precision"], s["salary"]["recall"]) == (0.0, 0.0)


def test_unstated_arrangement_ignored() -> None:
    def opening(*arr: str) -> dict[str, Any]:
        return {"arrangements": list(arr), "places": [], "placeStrictness": "unstated"}

    s = score_jobs([_job(openings=[opening("unstated")])], [_job(openings=[opening("remote")])])
    assert (
        s["openings"]["arrangements"]["precision"],
        s["openings"]["arrangements"]["recall"],
    ) == (0.0, 0.0)
    s = score_jobs(
        [_job(openings=[opening("unstated", "remote")])], [_job(openings=[opening("remote")])]
    )
    assert (
        s["openings"]["arrangements"]["precision"] == s["openings"]["arrangements"]["recall"] == 1.0
    )


def test_places_keys() -> None:
    gold_places = [
        {"kind": "city", "name": "Berlin", "countryCode": "DE"},
        {"kind": "country", "code": "PL"},
    ]
    pred_places = [{"kind": "city", "name": "berlin", "countryCode": "DE"}]
    gold = [
        _job(openings=[{"arrangements": [], "places": gold_places, "placeStrictness": "limit"}])
    ]
    pred = [
        _job(openings=[{"arrangements": [], "places": pred_places, "placeStrictness": "limit"}])
    ]
    s = score_jobs(gold, pred)["openings"]
    assert (s["places"]["precision"], s["places"]["recall"]) == (1.0, 0.5)
    assert s["strictness"]["precision"] == 1.0


def test_groups() -> None:
    reqs = [_req("aws", group="g1"), _req("gcp", group="g1")]
    gold = [_job(requirements=reqs, groups=[{"id": "g1", "min": 1}])]
    renamed = [_req("aws", group="x"), _req("gcp", group="x")]
    pred = [_job(requirements=renamed, groups=[{"id": "x", "min": 1}])]
    assert score_jobs(gold, pred)["requirements"]["groups"]["f1"] == 1.0


def test_segments_unknown_is_abstain() -> None:
    gold = [
        [DocSegment(start=0, end=5, label="req_must"), DocSegment(start=6, end=9, label="about")]
    ]
    pred = [
        [DocSegment(start=0, end=5, label="unknown"), DocSegment(start=6, end=9, label="about")]
    ]
    s = score_segments(gold, pred)
    assert s["per_label"]["req_must"]["recall"] == 0.0
    assert "unknown" not in s["per_label"]
    assert s["per_label"]["about"]["precision"] == 1.0
    assert s["coverage"] == 0.5
