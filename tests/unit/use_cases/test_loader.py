import re
from pathlib import Path

import pytest
import yaml

from app.core.contracts import PhoneConstraints, RatingConstraints
from app.core.exceptions import UseCaseValidationError
from app.use_cases.loader import load_use_case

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
