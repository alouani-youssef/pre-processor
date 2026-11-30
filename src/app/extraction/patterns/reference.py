"""Booking references: `REF-33214`, `BK-2026-1042`, or plain digits after a cue word."""

import re

from app.core.contracts import Entity, ProcessingContext

from ._base import make_entity

_PREFIXED = re.compile(r"(?<![\w-])(?:[A-Z]{2,4}|(?i:ref|bk|res))(?:-\d{2,8})+(?![\w-])")
_CUED = re.compile(
    r"(?i:\b(?:reference|ref|booking|confirmation|réf|référence|réservation|dossier|numéro)\b"
    r"|n°|#)"
    r"[^\d\n]{0,20}?(?<![\w-])(\d{4,10})(?![\w-])"
)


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
        ]
        return sorted(out, key=lambda e: e.start)
