"""Phone numbers normalized to E.164 with `phonenumbers`. Unparsable ones stay candidates."""

import re

import phonenumbers

from app.core.contracts import Entity, ProcessingContext

from ._base import make_entity

# Letters may touch the number ("tel:0612…", "WhatsApp+212…"); digits, dashes and a
# digit followed by "." or ":" may not, which keeps references, times and dates out.
_CANDIDATE = re.compile(r"(?<![\d+\-_])(?<!\d[.:])(?:\+|\()?\d[\d\s().\-]{5,}\d(?![\w\-])")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MIN_DIGITS, _MAX_DIGITS = 7, 15


class PhoneExtractor:
    name = "pattern.phone"

    def __init__(self, default_region: str = "MA") -> None:
        self._region = default_region

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        out: list[Entity] = []
        for m in _CANDIDATE.finditer(text):
            raw = m.group()
            digits = sum(c.isdigit() for c in raw)
            if not _MIN_DIGITS <= digits <= _MAX_DIGITS or _ISO_DATE.match(raw):
                continue
            value: str | None = None
            valid = False
            region = None
            try:
                parsed = phonenumbers.parse(raw, self._region)
                value = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
                valid = phonenumbers.is_valid_number(parsed)
                region = phonenumbers.region_code_for_number(parsed)
            except phonenumbers.NumberParseException:
                pass
            out.append(
                make_entity(
                    self.name, "phone", text, m.start(), m.end(), value, valid=valid, region=region
                )
            )
        return out
