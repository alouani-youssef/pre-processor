from collections import Counter
from pathlib import Path

from job_cases import distinct_words, make_case, write_cases

from app.datasets.jobs import load_cases, near_duplicate_groups, split_cases

SENIORITY = ["senior", "unstated", "mid", "staff", "junior"]
ROLES = ["fullstack_engineer", "backend_engineer", "ai_engineer", "devrel", "qa_manual"]


def _varied(n: int) -> list:
    return [
        make_case(
            f"{i:03d}",
            title=distinct_words(i, 3),
            description=distinct_words(i + 1000, 20),
            seniority=SENIORITY[i % 2] if i % 5 else SENIORITY[i % 5],
            roleKind=ROLES[0] if i % 3 else ROLES[i % 5],
        )
        for i in range(n)
    ]


def test_load_cases_reads_json(tmp_path: Path) -> None:
    write_cases(tmp_path, [make_case("b", title="B"), make_case("a", title="A")])
    cases = load_cases(tmp_path)
    assert [c.id for c in cases] == ["a", "b"]
    assert cases[0].title == "A" and cases[0].expected["seniority"] == "unstated"


def test_near_duplicates_grouped() -> None:
    text = "We are hiring a senior backend engineer to build payment APIs in Go and Postgres."
    cases = [
        make_case("1", title="Backend Engineer", description=text),
        make_case("2", title="Backend Engineer", description=text.replace("payment", "billing")),
        make_case("3", title="Designer", description="Figma, research and prototypes daily."),
    ]
    groups = near_duplicate_groups(cases)
    assert groups[0] == groups[1] != groups[2]


def test_split_sizes_and_determinism() -> None:
    cases = _varied(94)
    train, eval_ = split_cases(cases)
    assert (len(train), len(eval_)) == (70, 24)
    assert not set(train) & set(eval_)
    assert split_cases(cases) == (train, eval_)


def test_groups_never_cross() -> None:
    text = "Build the data platform with Spark, Airflow and dbt for analytics teams worldwide."
    cases = _varied(40) + [
        make_case("dup1", title="Data Engineer", description=text, seniority="senior"),
        make_case("dup2", title="Data Engineer", description=text + " Remote.", seniority="senior"),
    ]
    train, eval_ = split_cases(cases, eval_size=10)
    assert ({"dup1", "dup2"} <= set(train)) or ({"dup1", "dup2"} <= set(eval_))


def test_large_strata_represented() -> None:
    cases = _varied(94)
    _, eval_ = split_cases(cases)
    by_id = {c.id: c for c in cases}
    role_counts = Counter(c.expected["roleKind"] for c in cases)

    def stratum(c) -> tuple[str, str]:  # type: ignore[no-untyped-def]
        role = c.expected["roleKind"]
        return (c.expected["seniority"], role if role_counts[role] >= 5 else "rare")

    sizes = Counter(stratum(c) for c in cases)
    covered = {stratum(by_id[i]) for i in eval_}
    assert all(s in covered for s, n in sizes.items() if n >= 4)
