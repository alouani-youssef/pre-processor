"""Booking references: `REF-33214`, `BK-2026-1042`, or plain digits after a cue word."""

import re

from app.core.contracts import Entity, ProcessingContext

from ._base import make_entity

_PREFIXED = re.compile(r"(?<![\w-])(?:[A-Z]{2,4}|(?i:ref|bk|res))(?:-\d{2,8})+(?![\w-])")
# A cue word, then only separators or fillers ("number", "n°", "is", ":"), then the digits.
# "for", "at", "pour", "de téléphone" break the link, so years, times and counts stay out.
_CUED = re.compile(
    r"(?i:\b(?:reference|ref|booking|confirmation|réf|référence|réservation|dossier|numéro)\b"
    r"|n°|#)"
    r"(?i:\s*(?:(?:number|no|numéro|num|is|est)\b\.?|n°|[:#.]))*\s*"
    r"(\d{4,10})(?![\w-])"
)
_YEAR = re.compile(r"^(?:19|20)\d\d$")
_PHONE_SHAPED = re.compile(r"^0\d{9}$")


class ReferenceExtractor:
    name = "pattern.reference"

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        out = [
            make_entity(
                self.name, "reference", text, m.start(), m.end(), m.group().upper(), form="prefixed"
            )
            for m in _PREFIXED.finditer(text)
        ]
        out += [
            make_entity(self.name, "reference", text, m.start(1), m.end(1), m.group(1), form="cued")
            for m in _CUED.finditer(text)
            if not _YEAR.match(m.group(1)) and not _PHONE_SHAPED.match(m.group(1))
        ]
        return sorted(out, key=lambda e: e.start)
