from pathlib import Path

from app.documents import KeywordRule, KeywordRules

ROOT = Path(__file__).resolve().parents[3]


def _rules(*pairs: tuple[str, str]) -> KeywordRules:
    return KeywordRules([KeywordRule(pattern=p, value=v) for p, v in pairs])


def test_first_enabled_rule_wins() -> None:
    rules = _rules((r"\bsenior\b", "senior"), (r"\bstaff\b", "staff"))
    rules.fit(
        ["Senior Dev", "Senior QA", "Staff Eng", "Staff SRE"],
        ["senior", "senior", "staff", "staff"],
    )
    assert rules.predict("Senior/Staff Engineer") == "senior"
    assert rules.predict("Engineer") is None


def test_rule_below_target_is_disabled() -> None:
    rules = _rules((r"platform", "platform_engineer"))
    report = rules.fit(
        ["Platform A", "Platform B"], ["platform_engineer", "site_reliability_engineer"]
    )
    assert report["platform"] == {"fired": 2, "precision": 0.5, "enabled": False}
    assert rules.predict("Platform Engineer") is None


def test_rule_needs_min_support() -> None:
    rules = _rules((r"devrel", "devrel"))
    assert rules.fit(["DevRel Engineer"], ["devrel"])["devrel"]["enabled"] is False
    assert rules.predict("DevRel") is None


def test_unfitted_rules_predict_nothing() -> None:
    assert _rules((r"senior", "senior")).predict("Senior") is None


def test_from_yaml(tmp_path: Path) -> None:
    path = tmp_path / "rules.yaml"
    path.write_text("seniority:\n  - {pattern: '\\bsenior\\b', value: senior}\n")
    rules = KeywordRules.from_yaml(path, "seniority")
    rules.fit(["Senior A", "Senior B"], ["senior", "senior"])
    assert rules.predict("senior engineer") == "senior"


def test_title_rules_file_loads() -> None:
    path = ROOT / "uses_cases/job_description/dictionaries/title_rules.yaml"
    for key in ("seniority", "role_kind"):
        assert KeywordRules.from_yaml(path, key).rules
