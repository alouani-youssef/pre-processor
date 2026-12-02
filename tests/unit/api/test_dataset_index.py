import os
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from app.api.dataset_index import (
    DatasetFilters,
    DatasetNotFound,
    DatasetUnreadable,
    load_dataset_index,
    query_dataset,
)
from app.datasets.validation import validate
from app.use_cases.loader import load_use_case

REPO_ROOT = Path(__file__).resolve().parents[3]
UC = "reservation_management"

HEADER = {
    "name": "t",
    "version": "1",
    "language": "en",
    "domain": UC,
    "entity_schema": {"name": UC, "version": 4},
    "reference_date": "2026-11-30",
    "reference_timezone": "Africa/Casablanca",
    "reference_time": "2026-11-30T08:00:00Z",
}


def ex(eid: str, text: str, intent: str = "reservation.create", **kw: Any) -> dict[str, Any]:
    return {"id": eid, "intent": intent, "text": text, "entities": kw.get("entities", [])}


def span(text: str, part: str, type_: str, **extra: Any) -> dict[str, Any]:
    start = text.index(part)
    return {"type": type_, "value": part, "start": start, "end": start + len(part), **extra}


@pytest.fixture
def setup(tmp_path: Path) -> tuple[Path, Path, Any]:
    uc_dir = tmp_path / UC
    (uc_dir / "en").mkdir(parents=True)
    def_path = uc_dir / "def.yaml"
    shutil.copy(REPO_ROOT / "uses_cases" / UC / "def.yaml", def_path)
    return uc_dir / "en" / "train.yaml", def_path, load_use_case(def_path)


def write(path: Path, examples: list[dict[str, Any]], header: dict[str, Any] = HEADER) -> None:
    path.write_text(yaml.safe_dump({"dataset": {**header, "examples": examples}}), "utf-8")


def ids(page: Any) -> list[str]:
    return [e.id for e, _ in page.examples]


def test_pages_in_file_order(setup: Any) -> None:
    path, def_path, uc = setup
    write(path, [ex(f"E{i}", f"book a table number {i}") for i in range(1, 6)])
    index = load_dataset_index(path, def_path, uc)
    page = query_dataset(index, DatasetFilters(), offset=2, limit=2)
    assert ids(page) == ["E3", "E4"]
    assert page.total == page.total_all == 5
    empty = query_dataset(index, DatasetFilters(), offset=10, limit=2)
    assert ids(empty) == [] and empty.total == 5


def _filter_fixture(path: Path) -> None:
    t1 = "Book for Ann please"
    t2 = "Cancel the booking for Bob"
    t3 = "Change from 7 PM to 8 PM"
    t4 = "Is there a deposit for Zed"
    write(
        path,
        [
            ex("A1", t1, entities=[span(t1, "Ann", "customer_name")]),
            ex("B2", t2, "reservation.cancel", entities=[span(t2, "Bob", "customer_name")]),
            ex(
                "C3",
                t3,
                "reservation.modify",
                entities=[
                    span(t3, "7 PM", "booking_time", role="previous", normalized="19:00"),
                    span(t3, "8 PM", "booking_time", role="new", normalized="20:00"),
                ],
            ),
            ex(
                "D4",
                t4,
                "policy.inquiry",
                entities=[
                    {"type": "customer_name", "value": "Nope", "start": 0, "end": 4},  # invalid
                    {"type": "policy_topic", "value": "deposit"},
                ],
            ),
        ],
    )


def test_each_filter(setup: Any) -> None:
    path, def_path, uc = setup
    _filter_fixture(path)
    index = load_dataset_index(path, def_path, uc)

    def q(**kw: Any) -> list[str]:
        return ids(query_dataset(index, DatasetFilters(**kw), offset=0, limit=50))

    assert q(q="b2") == ["B2"]
    assert q(q="CANCEL") == ["B2"]
    assert q(intent="reservation.modify") == ["C3"]
    assert q(entity="customer_name") == ["A1", "B2"]  # D4's span is invalid
    assert q(role="new") == ["C3"]
    assert q(label="policy_topic") == ["D4"]
    assert q(issues="error") == ["D4"]
    assert "D4" in q(issues="any")


def test_filters_combine_with_and(setup: Any) -> None:
    path, def_path, uc = setup
    _filter_fixture(path)
    index = load_dataset_index(path, def_path, uc)
    page = query_dataset(
        index, DatasetFilters(entity="customer_name", intent="reservation.cancel"), 0, 50
    )
    assert ids(page) == ["B2"] and page.total == 1


def test_facets_exclude_own_dimension(setup: Any) -> None:
    path, def_path, uc = setup
    _filter_fixture(path)
    index = load_dataset_index(path, def_path, uc)
    page = query_dataset(index, DatasetFilters(intent="reservation.modify"), 0, 50)
    assert page.facets["intents"]["reservation.create"] == 1
    assert page.facets["intents"]["reservation.cancel"] == 1
    assert page.facets["entities"] == {"booking_time": 1}  # two spans, one example
    assert page.facets["roles"] == {"previous": 1, "new": 1}
    assert set(page.facets["issues"]) == {"any", "error", "warning"}
    unfiltered = query_dataset(index, DatasetFilters(), 0, 50)
    assert unfiltered.facets["entities"]["customer_name"] == 2
    assert unfiltered.facets["labels"] == {"policy_topic": 1}


def test_issue_attached_to_every_duplicate(setup: Any) -> None:
    path, def_path, uc = setup
    write(path, [ex("D", "book a table"), ex("D", "book another table")])
    index = load_dataset_index(path, def_path, uc)
    page = query_dataset(index, DatasetFilters(), 0, 50)
    dup = [[i.code for i in issues] for _, issues in page.examples]
    assert all("duplicate_id" in codes for codes in dup)
    # totals count issues, not the rows they are attached to
    raw = yaml.safe_load(path.read_text("utf-8"))
    expected = sum(1 for i in validate(raw, uc) if i.severity == "error")
    assert index.issue_totals["error"] == expected


def test_file_issues(setup: Any) -> None:
    path, def_path, uc = setup
    header = {k: v for k, v in HEADER.items() if k != "language"}
    examples = [ex(f"E{i}", f"book table {i}") for i in range(3)]
    examples.append({"id": "GHOST", "intent": "reservation.create"})  # no text: skipped
    write(path, examples, header)
    index = load_dataset_index(path, def_path, uc)
    assert any(i.example_id is None for i in index.file_issues)
    assert any(i.example_id == "GHOST" for i in index.file_issues)
    assert index.file_issues  # independent of paging
    assert query_dataset(index, DatasetFilters(), 2, 1).total_all == 3


def test_cache_invalidates_on_file_change(setup: Any) -> None:
    path, def_path, uc = setup
    write(path, [ex("E1", "first text")])
    first = load_dataset_index(path, def_path, uc)
    assert load_dataset_index(path, def_path, uc) is first
    write(path, [ex("E1", "second text, longer")])
    t = path.stat().st_mtime_ns
    os.utime(path, ns=(t, t + 10**9))
    second = load_dataset_index(path, def_path, uc)
    assert second.examples[0].text == "second text, longer"
    assert second.revision != first.revision


def test_unreadable_and_missing(setup: Any) -> None:
    path, def_path, uc = setup
    with pytest.raises(DatasetNotFound):
        load_dataset_index(path, def_path, uc)
    path.write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(DatasetUnreadable):
        load_dataset_index(path, def_path, uc)
    path.write_text("dataset: [unclosed", "utf-8")
    with pytest.raises(DatasetUnreadable):
        load_dataset_index(path, def_path, uc)
    path.write_text("just: a mapping\n", "utf-8")
    with pytest.raises(DatasetUnreadable):
        load_dataset_index(path, def_path, uc)
