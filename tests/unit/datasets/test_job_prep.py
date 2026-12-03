import json
from pathlib import Path
from typing import Any

import yaml
from job_cases import distinct_words, make_case, requirement, write_cases

from app.datasets.__main__ import main
from app.datasets.jobs import (
    JobCase,
    align_requirements,
    prelabel_segments,
    prepare_jobs,
    seed_skills,
)
from app.documents import DocEntity, load_document_dataset, segment, split_issues


def _align(case: JobCase) -> tuple[list[DocEntity], list[str]]:
    return align_requirements(case, segment(case.description))


def _posting(i: int) -> JobCase:
    description = (
        f"{distinct_words(i, 25)}.\n\nRequirements\n * Python and SQL\n\n"
        "Nice to have\n * Docker\n\nBenefits\n * Remote work."
    )
    return make_case(
        f"c{i:02d}",
        title=f"Engineer {distinct_words(i, 2)}",
        description=description,
        seniority="senior" if i % 2 else "unstated",
        roleKind="backend_engineer",
        requirements=[
            requirement("Python", "python"),
            requirement("SQL", "sql"),
            requirement("Docker", "docker", "nice"),
        ],
    )


def test_alignment_prefers_bullet_over_heading() -> None:
    case = make_case(
        "1",
        title="Python Developer",
        description="Python Developer\n\nRequirements\n * Python and SQL",
        requirements=[requirement("Python", "python")],
    )
    entities, unaligned = _align(case)
    assert unaligned == []
    (e,) = entities
    bullet = case.description.index("Python and SQL")
    assert e.field == "text" and e.value == "Python" and e.start == bullet
    assert e.normalized == "python" and e.attributes["kind"] == "must"


def test_alignment_falls_back_to_title() -> None:
    case = make_case(
        "1",
        title="Rust Engineer",
        description="We build ledgers.",
        requirements=[requirement("Rust", "rust", "main")],
    )
    (e,), _ = _align(case)
    assert (e.field, e.start, e.end) == ("title", 0, 4)


def test_unaligned_is_reported() -> None:
    case = make_case("1", requirements=[requirement("Kotlin", "kotlin")])
    entities, unaligned = _align(case)
    assert entities == [] and unaligned == ["Kotlin"]


def test_word_boundaries() -> None:
    case = make_case(
        "1",
        title="Engineer",
        description="We work at Google.",
        requirements=[requirement("Go", "go")],
    )
    assert _align(case) == ([], ["Go"])


def test_prelabel_kinds_and_headings() -> None:
    text = (
        "We are a small team.\n\nRequirements\n * Python daily\n\n"
        "Nice to have:\n * Some cloud exposure\n\nBenefits\n * Gym budget"
    )
    case = make_case("1", description=text, requirements=[requirement("Python", "python")])
    segments = segment(text)
    entities, _ = align_requirements(case, segments)
    labels = {text[s.start : s.end]: s.label for s in prelabel_segments(segments, entities)}
    assert labels["Python daily"] == "req_must"
    assert labels["Some cloud exposure"] == "req_nice"
    assert labels["Gym budget"] == "benefits"
    assert labels["We are a small team."] == "about"
    assert all(s.source == "auto" for s in prelabel_segments(segments, entities))


def test_seed_skills_train_only_and_ambiguous() -> None:
    cases = [
        make_case("1", requirements=[requirement("Node.js", "nodejs"), requirement("Go", "go")]),
        make_case(
            "2", requirements=[requirement("NodeJS", "nodejs"), requirement("node.js", "nodejs")]
        ),
        make_case("3", requirements=[requirement("Kafka", None)]),
    ]
    assert seed_skills(cases) == {
        "go": {"aliases": ["Go"], "ambiguous_aliases": ["Go"]},
        "nodejs": {"aliases": ["Node.js", "NodeJS"], "ambiguous_aliases": []},
    }


def _prepare(tmp_path: Path) -> tuple[Path, Path]:
    cases_dir, out = tmp_path / "cases", tmp_path / "out"
    write_cases(cases_dir, [_posting(i) for i in range(30)])
    return cases_dir, out


def test_prepare_jobs_end_to_end(tmp_path: Path) -> None:
    cases_dir, out = _prepare(tmp_path)
    report = prepare_jobs(cases_dir, out, eval_size=6)
    train = load_document_dataset(out / "en/train.yaml")
    eval_ = load_document_dataset(out / "en/eval.yaml")
    assert (report.train, report.eval) == (24, 6)
    assert (len(train.examples), len(eval_.examples)) == (24, 6)
    assert split_issues(train, eval_) == []
    assert train.name == "job_description_train" and eval_.kind == "document"
    ex = train.examples[0]
    assert ex.intent == "job.posting" and ex.labels["role_kind"] == "backend_engineer"
    assert ex.expected["requirements"][0]["code"] == "python"
    skills: dict[str, Any] = yaml.safe_load((out / "dictionaries/skills.yaml").read_text())
    assert set(skills["skills"]) == {"python", "sql", "docker"}
    saved = json.loads((out / "en/prep_report.json").read_text())
    assert saved["unaligned"] == []


def test_cli_prepare_jobs(tmp_path: Path, capsys: Any) -> None:
    cases_dir, out = _prepare(tmp_path)
    argv = ["prepare-jobs", "--cases", str(cases_dir), "--out", str(out), "--eval-size", "6"]
    assert main(argv) == 0
    printed = capsys.readouterr().out
    assert "train 24" in printed and "unaligned 0" in printed


def test_alignment_respects_code_boundaries() -> None:
    text = "- C++ and C"
    case = make_case("1", description=text, requirements=[requirement("C", "c")])
    (e,), _ = _align(case)
    assert e.start == 10


def test_alignment_prefers_exact_case() -> None:
    text = "We go fast.\n\nRequirements\n * Go and SQL"
    case = make_case("1", description=text, requirements=[requirement("Go", "go")])
    (e,), _ = _align(case)
    assert e.start == text.index("Go and")


def test_missing_label_not_stored() -> None:
    from app.datasets.jobs import to_example

    example, _ = to_example(make_case("1", sponsorship=None))
    assert "sponsorship" not in example.labels


def test_seed_drops_phrase_aliases() -> None:
    cases = [
        make_case(
            "1",
            requirements=[
                requirement("React / Next.js", "nextjs"),
                requirement("Next.js", "nextjs"),
                requirement("Back-end services in Go", "go_backend"),
            ],
        )
    ]
    skills = seed_skills(cases)
    assert skills["nextjs"]["aliases"] == ["Next.js"]
    assert "go_backend" not in skills


def test_generic_words_are_ambiguous() -> None:
    skills = seed_skills([make_case("1", requirements=[requirement("REST", "rest")])])
    assert skills["rest"]["ambiguous_aliases"] == ["REST"]
