import json
from pathlib import Path

from job_cases import distinct_words, make_case, requirement, write_cases

from app.datasets.jobs import JobCase, prepare_jobs
from app.evaluation.jobs_baseline import main, pick_threshold, run_baseline

ROLES = ["backend_engineer", "frontend_engineer"]


def _posting(i: int, role: str) -> JobCase:
    description = (
        f"{distinct_words(i, 25)}.\n\nRequirements\n * Strong Python and SQL skills\n\n"
        "Nice to have\n * Docker in production\n\nBenefits\n * Remote work budget."
    )
    return make_case(
        f"c{i:02d}",
        title=f"{role.split('_')[0].title()} Engineer {distinct_words(i, 2)}",
        description=description,
        roleKind=role,
        seniority="senior" if i % 2 else "unstated",
        requirements=[
            requirement("Python", "python"),
            requirement("SQL", "sql"),
            requirement("Docker", "docker", "nice"),
        ],
    )


def _prepared(tmp_path: Path) -> Path:
    cases = [_posting(i, ROLES[i % 2]) for i in range(23)]
    cases.append(_posting(99, "devrel"))  # a role kind that may only be in eval
    write_cases(tmp_path / "cases", cases)
    prepare_jobs(tmp_path / "cases", tmp_path / "uc", eval_size=6)
    return tmp_path / "uc"


def test_pick_threshold_lowest_meeting_target() -> None:
    assert pick_threshold([0.9, 0.8, 0.6, 0.4], [True, True, False, True], 1.0) == 0.65


def test_pick_threshold_none_when_unreachable() -> None:
    assert pick_threshold([0.9, 0.8], [False, False], 0.9) is None


def test_run_baseline_on_synthetic_dataset(tmp_path: Path) -> None:
    result = run_baseline(_prepared(tmp_path))
    assert {"jobs", "segments", "thresholds", "train", "eval"} <= result.keys()
    assert result["jobs"]["requirements"]["codes"]["precision"] >= 0.9
    assert result["jobs"]["years"]["precision"] == 0.0
    assert result["jobs"]["labels"]["roleKind"]["per_class"]


def test_main_writes_metrics(tmp_path: Path) -> None:
    root, out = _prepared(tmp_path), tmp_path / "metrics.json"
    assert main(["--root", str(root), "--out", str(out)]) == 0
    assert "requirements" in json.loads(out.read_text())["jobs"]


def test_cv_threshold_groups_keep_duplicates_together() -> None:
    from job_cases import distinct_words

    from app.evaluation.jobs_baseline import cv_threshold

    texts, labels, groups = [], [], []
    for i in range(20):
        for _ in range(2):  # every text appears twice, in the same group
            texts.append(distinct_words(i, 6))
            labels.append("a" if i % 2 else "b")
            groups.append(i)
    leaky = cv_threshold(texts, labels, target=1.0)
    grouped = cv_threshold(texts, labels, target=1.0, groups=groups)
    assert leaky is not None  # copies in the training fold make every text look easy
    assert grouped is None or grouped > leaky


def _example(text: str, title: str = "Engineer"):  # type: ignore[no-untyped-def]
    from app.documents import DocExample

    return DocExample(id="1", title=title, text=text, intent="job.posting")


def _matcher(ambiguous: bool = False):  # type: ignore[no-untyped-def]
    from app.documents import DictionaryEntry, DictionaryMatcher

    return DictionaryMatcher(
        [
            DictionaryEntry(code="python", aliases=["Python"]),
            DictionaryEntry(code="rest", aliases=["REST"], ambiguous_aliases=["REST"]),
        ]
    )


def test_skills_not_emitted_from_about() -> None:
    from app.documents import DocSegment
    from app.evaluation.jobs_baseline import _requirements

    text = "We love Python here."
    about = [DocSegment(start=0, end=len(text), label="about")]
    assert _requirements(_example(text), about, _matcher()) == []
    unknown = [DocSegment(start=0, end=len(text), label="unknown")]
    (req,) = _requirements(_example(text), unknown, _matcher())
    assert req["code"] == "python" and req["kind"] is None


def test_ambiguous_lowercase_dropped() -> None:
    from app.documents import DocSegment
    from app.evaluation.jobs_baseline import _requirements

    for text, expected in (("rest of the stack", []), ("REST APIs", ["rest"])):
        seg = [DocSegment(start=0, end=len(text), label="req_must")]
        assert [r["code"] for r in _requirements(_example(text), seg, _matcher())] == expected


def test_title_rule_wins(tmp_path: Path) -> None:
    cases = [_posting(i, ROLES[i % 2]) for i in range(24)]
    cases = [
        make_case(
            c.id,
            title=f"Senior {c.title}",
            description=c.description,
            **{**c.expected, "seniority": "senior"},
        )
        for c in cases
    ]
    write_cases(tmp_path / "cases", cases)
    prepare_jobs(tmp_path / "cases", tmp_path / "uc", eval_size=6)
    rules = tmp_path / "uc/dictionaries/title_rules.yaml"
    rules.write_text("seniority:\n  - {pattern: '\\bsenior\\b', value: senior}\n")
    labels = run_baseline(tmp_path / "uc")["jobs"]["labels"]["seniority"]
    assert labels["coverage"] == 1.0 and labels["precision"] == 1.0


def test_lowercase_ambiguous_alias_needs_capitalised_occurrence() -> None:
    from app.documents import DictionaryEntry, DictionaryMatcher, DocSegment
    from app.evaluation.jobs_baseline import _requirements

    m = DictionaryMatcher(
        [DictionaryEntry(code="agents", aliases=["agents"], ambiguous_aliases=["agents"])]
    )
    for text, expected in (("build agents daily", []), ("Agents SDK", [])):
        seg = [DocSegment(start=0, end=len(text), label="req_must")]
        assert [r["code"] for r in _requirements(_example(text), seg, m)] == expected


def _fake_encoder_factory():  # type: ignore[no-untyped-def]
    import sys

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "classification"))
    from fake_encoder import FakeEncoder

    from app.classification.encoder import CachedEncoder, EncoderClassifier

    encoder = CachedEncoder(FakeEncoder())
    return lambda: EncoderClassifier(encoder)


def test_run_baseline_with_fake_encoder(tmp_path: Path) -> None:
    result = run_baseline(
        _prepared(tmp_path), factory=_fake_encoder_factory(), classifier="encoder"
    )
    assert result["classifier"] == "encoder"
    assert {"jobs", "segments", "thresholds"} <= result.keys()


def test_cv_threshold_uses_factory() -> None:
    from app.classification.model import TextClassifier
    from app.evaluation.jobs_baseline import cv_threshold

    calls = []

    def factory() -> TextClassifier:
        calls.append(1)
        return TextClassifier()

    texts = [distinct_words(i, 5) for i in range(10)]
    labels = ["a" if i % 2 else "b" for i in range(10)]
    cv_threshold(texts, labels, 0.9, folds=5, factory=factory)
    assert len(calls) == 5


def test_segment_factory_is_separate(tmp_path: Path) -> None:
    from app.classification.model import TextClassifier

    used = []

    def seg() -> TextClassifier:
        used.append(1)
        return TextClassifier()

    run_baseline(_prepared(tmp_path), segment_factory=seg)
    assert used
