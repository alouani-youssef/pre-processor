import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.core.contracts import PhoneConstraints, RatingConstraints
from app.core.exceptions import UseCaseValidationError
from app.use_cases.loader import load_use_case, resolve_use_case_file

ONTOLOGY = Path("uses_cases/reservation_management/def.yaml")


def test_loads_reservation_ontology() -> None:
    uc = load_use_case(ONTOLOGY)
    assert uc.name == "reservation_management" and uc.languages == ["en", "fr"]
    assert len(uc.intents) == 11 and uc.intents[-1].name == "none"
    required = {s.name for s in uc.slots_for("reservation.create") if s.required}
    assert required == {"party_size", "booking_date", "booking_time", "customer_name"}
    t = uc.thresholds
    assert (t.language, t.intent, t.slot) == (0.80, 0.50, 0.50)


def test_ontology_v02_entity_rules() -> None:
    uc = load_use_case(ONTOLOGY)
    entities = {e.name: e for e in uc.entities}
    assert "previous_value" not in entities and "new_value" not in entities
    assert "feedback_rating" not in entities
    rating = entities["stated_rating"]
    assert rating.type == "rating" and rating.constraints == RatingConstraints(scales=[5, 10])
    assert entities["phone"].constraints == PhoneConstraints(default_region="MA")
    status = entities["reservation_status"]
    assert status.aliases is not None and set(status.aliases) == {"en", "fr"}
    assert status.aliases["fr"]["en attente"] == "pending"
    labels = {lb.name: lb for lb in uc.labels}
    assert labels["feedback_rating"].allowed_values == ["1", "2", "3", "4", "5"]
    slot = {s.name: s for s in uc.slots_for("feedback.submit")}["feedback_rating"]
    assert slot.accepted_entities == ["stated_rating"]
    assert slot.accepted_labels == ["feedback_rating"]


def test_ontology_covers_dataset_intents_and_types() -> None:
    uc = load_use_case(ONTOLOGY)
    intents = {i.name for i in uc.intents}
    roles = {"previous_value", "new_value"}
    known_types = {e.name for e in uc.entities} | {lb.name for lb in uc.labels} | roles
    for path in [*Path("uses_cases/reservation_management/en").glob("*.yaml"), *Path("uses_cases/reservation_management/fr").glob("*.yaml")]:
        for example in yaml.safe_load(path.read_text())["dataset"]["examples"]:
            assert example["intent"] in intents, (path, example["id"])
            for ent in example.get("entities") or []:
                assert ent["type"] in known_types, (path, example["id"], ent["type"])


def test_loader_missing_file(tmp_path: Path) -> None:
    missing = tmp_path / "nope.yaml"
    with pytest.raises(UseCaseValidationError, match="use case file not found"):
        load_use_case(missing)


def test_loader_invalid_yaml(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: [unclosed")
    with pytest.raises(UseCaseValidationError, match=re.escape(str(bad))):
        load_use_case(bad)


def test_loader_non_mapping(tmp_path: Path) -> None:
    bad = tmp_path / "list.yaml"
    bad.write_text("- a\n- b\n")
    with pytest.raises(UseCaseValidationError, match="mapping"):
        load_use_case(bad)


def test_loader_reports_unknown_entity_with_path(tmp_path: Path) -> None:
    data = yaml.safe_load(ONTOLOGY.read_text())
    data["slots"]["reservation.create"][0]["accepted_entities"] = ["nope"]
    broken = tmp_path / "broken.yaml"
    broken.write_text(yaml.safe_dump(data))
    with pytest.raises(UseCaseValidationError) as info:
        load_use_case(broken)
    assert str(broken) in str(info.value)
    assert "unknown entity 'nope'" in str(info.value)


# --- document use cases (J2): referenced files ---

JOB_DEF = Path("uses_cases/job_description/def.yaml")


def _document(
    tmp_path: Path, rule_file: Any = None, rules: Any = None, **label: Any
) -> Path:
    """Write a document def.yaml (one label `level`, rules file `rules.yaml`) into tmp_path."""
    data = {
        "name": "d",
        "version": 1,
        "languages": ["en"],
        "intents": [{"name": "doc.posting"}],
        "entities": [],
        "input_fields": ["title"],
        "segments": {"labels": ["about", "req_must"]},
        "labels": [
            {
                "name": "level",
                "allowed_values": ["high", "low", "unstated"],
                "rules": rules or {"file": "rules.yaml"},
                **label,
            }
        ],
        "dictionaries": {"skills": {"file": "skills.yaml"}},
    }
    (tmp_path / "skills.yaml").write_text("skills: {}\n")
    if rule_file is not None:
        (tmp_path / "rules.yaml").write_text(yaml.safe_dump(rule_file))
    path = tmp_path / "def.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


GOOD_RULES = {"level": [{"pattern": r"\bhigh\b", "value": "high"}]}


def test_document_files_resolve(tmp_path: Path) -> None:
    uc = load_use_case(_document(tmp_path, GOOD_RULES))
    assert uc.is_document
    assert resolve_use_case_file(tmp_path / "def.yaml", "rules.yaml") == (
        tmp_path / "rules.yaml"
    ).resolve()


def test_job_description_def_loads() -> None:
    from app.datasets.jobs import SEGMENT_LABELS

    uc = load_use_case(JOB_DEF)
    assert uc.is_document and uc.segments is not None
    assert tuple(uc.segments.labels) == SEGMENT_LABELS
    assert {lb.name for lb in uc.labels} == {"role_kind", "seniority", "sponsorship"}
    assert uc.input_fields == ["title"]


def test_missing_rules_file(tmp_path: Path) -> None:
    with pytest.raises(UseCaseValidationError, match="rules.yaml"):
        load_use_case(_document(tmp_path))


def test_path_escaping_folder(tmp_path: Path) -> None:
    inner = tmp_path / "uc"
    inner.mkdir()
    (tmp_path / "rules.yaml").write_text(yaml.safe_dump(GOOD_RULES))
    with pytest.raises(UseCaseValidationError, match="outside"):
        load_use_case(_document(inner, rules={"file": "../rules.yaml"}))


def test_absolute_path_rejected(tmp_path: Path) -> None:
    (tmp_path / "abs.yaml").write_text(yaml.safe_dump(GOOD_RULES))
    with pytest.raises(UseCaseValidationError, match="relative"):
        load_use_case(_document(tmp_path, rules={"file": str(tmp_path / "abs.yaml")}))


def test_rule_value_not_allowed(tmp_path: Path) -> None:
    rules = {"level": [{"pattern": "x", "value": "principal"}]}
    with pytest.raises(UseCaseValidationError, match="'principal' is not an allowed value"):
        load_use_case(_document(tmp_path, rules))


def test_rules_key_missing(tmp_path: Path) -> None:
    with pytest.raises(UseCaseValidationError, match="no rules"):
        load_use_case(_document(tmp_path, {"other": GOOD_RULES["level"]}))


def test_rules_key_override(tmp_path: Path) -> None:
    path = _document(tmp_path, {"other": GOOD_RULES["level"]})
    data = yaml.safe_load(path.read_text())
    data["labels"][0]["rules"]["key"] = "other"
    path.write_text(yaml.safe_dump(data))
    assert load_use_case(path).labels[0].rules is not None


def test_malformed_rule_entry(tmp_path: Path) -> None:
    with pytest.raises(UseCaseValidationError, match="pattern"):
        load_use_case(_document(tmp_path, {"level": [{"value": "high"}]}))


def test_missing_dictionary_file(tmp_path: Path) -> None:
    path = _document(tmp_path, GOOD_RULES)
    (tmp_path / "skills.yaml").unlink()
    with pytest.raises(UseCaseValidationError, match="skills.yaml"):
        load_use_case(path)


def test_invalid_rule_pattern(tmp_path: Path) -> None:
    with pytest.raises(UseCaseValidationError, match="invalid pattern"):
        load_use_case(_document(tmp_path, {"level": [{"pattern": "(", "value": "high"}]}))
