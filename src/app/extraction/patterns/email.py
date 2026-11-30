"""Email addresses, normalized to lowercase."""

import re

from app.core.contracts import Entity, ProcessingContext

from ._base import make_entity

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")


class EmailExtractor:
    name = "pattern.email"

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        return [
            make_entity(self.name, "email", text, m.start(), m.end(), m.group().lower())
            for m in _EMAIL.finditer(text)
        ]
