from app.core.contracts import Entity, ProcessingContext
from app.extraction.candidates import extract_candidates


class Pattern:
    name = "pattern.reference"

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        i = text.find("BK-2026-5544")
        if i < 0:
            return []
        return [
            Entity(
                type="reference",
                raw=text[i : i + 12],
                value="BK-2026-5544",
                start=i,
                end=i + 12,
                extractor=self.name,
            )
        ]


class RecordingDuckling:
    name = "duckling"

    def __init__(self) -> None:
        self.seen: list[str] = []

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        self.seen.append(text)
        i = text.find("December 22nd")
        if i < 0:
            return []
        start = i - 4  # "for December 22nd", like Duckling's span
        return [
            Entity(
                type="date",
                raw=text[start : i + 13],
                value="2026-12-22",
                start=start,
                end=i + 13,
                extractor="duckling",
            )
        ]


TEXT = "Please cancel reservation BK-2026-5544 for December 22nd."


def test_duckling_reads_text_with_pattern_spans_blanked(en: ProcessingContext) -> None:
    duckling = RecordingDuckling()
    extract_candidates(TEXT, en, first=[Pattern()], then=[duckling])
    (seen,) = duckling.seen
    assert len(seen) == len(TEXT)
    assert "BK-2026-5544" not in seen and seen[26:38] == " " * 12


def test_offsets_and_raw_refer_to_the_original_text(en: ProcessingContext) -> None:
    out = extract_candidates(TEXT, en, first=[Pattern()], then=[RecordingDuckling()])
    date = next(e for e in out if e.type == "date")
    assert TEXT[date.start : date.end] == date.raw == "for December 22nd"
    assert {e.type for e in out} == {"reference", "date"}


def test_status_spans_are_not_blanked(en: ProcessingContext) -> None:
    class Status:
        name = "dictionary.status"

        def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
            return [
                Entity(
                    type="status",
                    raw="confirmed",
                    value="confirmed",
                    start=0,
                    end=9,
                    extractor=self.name,
                )
            ]

    duckling = RecordingDuckling()
    extract_candidates("confirmed for December 22nd", en, first=[Status()], then=[duckling])
    assert duckling.seen == ["confirmed for December 22nd"]
