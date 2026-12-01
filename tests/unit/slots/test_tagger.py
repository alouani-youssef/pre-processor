from pathlib import Path
from typing import Any

import pytest

from app.core.contracts import Entity
from app.slots import SlotExample, SlotTagger, build_doc, load_language


def ent(type_: str, text: str, piece: str, value: Any = None) -> Entity:
    i = text.index(piece)
    return Entity(
        type=type_, raw=piece, value=value or piece, start=i, end=i + len(piece), extractor="test"
    )


def example(text: str, spans: list[tuple[str, str]], entities: list[Entity]) -> SlotExample:
    gold = []
    for slot, piece in spans:
        i = text.index(piece)
        gold.append((i, i + len(piece), slot))
    return SlotExample(text=text, entities=entities, spans=gold)


def booking(n: int, name: str, size: str, day: str) -> SlotExample:
    text = f"Book a table for {size} on {day} under {name} please"
    ents = [ent("number", text, size), ent("date", text, day)]
    return example(
        text, [("party_size", size), ("booking_date", day), ("customer_name", name)], ents
    )


NAMES = ["Karim", "Sara", "Alex", "Lina", "Omar", "Nadia", "Youssef", "Emma", "Hugo", "Ines"]
DAYS = ["Friday", "Monday", "Sunday", "tomorrow", "Saturday"]
TRAIN = [booking(i, NAMES[i % 10], str(2 + i % 6), DAYS[i % 5]) for i in range(40)]


@pytest.fixture(scope="module")
def tagger() -> SlotTagger:
    return SlotTagger.train("en", TRAIN, epochs=15, dev=[])


def test_build_doc_marks_entity_tokens(tagger: SlotTagger) -> None:
    text = "table for 4 on Friday"
    doc = build_doc(tagger.nlp, text, [ent("number", text, "4"), ent("date", text, "Friday")])
    assert [t.norm_ for t in doc] == ["table", "for", "__number__", "on", "__date__"]
    assert [t.text for t in doc] == ["table", "for", "4", "on", "Friday"]


def test_learns_slots_with_scores(tagger: SlotTagger) -> None:
    text = "Book a table for 3 on Sunday under Rania please"
    spans = tagger.tag(text, [ent("number", text, "3"), ent("date", text, "Sunday")])
    got = {(s.slot, s.text) for s in spans}
    assert {("party_size", "3"), ("booking_date", "Sunday")} <= got
    assert all(0.0 <= s.score <= 1.0 and text[s.start : s.end] == s.text for s in spans)


def test_filter_to_allowed_slots(tagger: SlotTagger) -> None:
    text = "Book a table for 3 on Sunday under Rania please"
    ents = [ent("number", text, "3"), ent("date", text, "Sunday")]
    spans = tagger.tag(text, ents, allowed={"booking_date"})
    assert {s.slot for s in spans} <= {"booking_date"}


def test_save_and_load(tagger: SlotTagger, tmp_path: Path) -> None:
    tagger.save(tmp_path / "model")
    loaded = SlotTagger.load(tmp_path / "model")
    text = "Book a table for 5 on Monday under Sara please"
    ents = [ent("number", text, "5"), ent("date", text, "Monday")]
    assert loaded.tag(text, ents) == tagger.tag(text, ents)
    assert loaded.labels == tagger.labels


def test_empty_text_has_no_spans(tagger: SlotTagger) -> None:
    assert tagger.tag("", []) == []


def test_load_language_has_vectors() -> None:
    nlp = load_language("en")
    assert nlp.vocab.vectors.shape[1] == 300 and nlp.pipe_names == []


def test_early_stopping_waits_for_min_epochs() -> None:
    """A noisy, flat dev score must not end training in the first epochs (FR stopped at 10
    and kept an early model: eval F1 0.771 vs 0.815 with the best epoch of a full run)."""
    progress: dict[str, int] = {}
    hopeless_dev = [example("zzz qqq", [], [])]  # no spans: dev F1 stays 0 every epoch
    SlotTagger.train("en", TRAIN[:10], hopeless_dev, epochs=30, progress=progress)
    assert progress["epochs"] >= 15
