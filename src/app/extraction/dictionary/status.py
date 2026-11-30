"""Status dictionary: EN/FR surface forms → canonical values (exact, normalized, fuzzy)."""

import re
import unicodedata
from collections.abc import Mapping, Sequence

from rapidfuzz import fuzz

from app.core.contracts import Entity, LanguageCode, ProcessingContext

_WORD = re.compile(r"\w+(?:['’]\w+)*")


def _fold(text: str) -> str:
    """Case-insensitive form with straight apostrophes and single spaces."""
    return " ".join(text.replace("’", "'").casefold().split())


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


class StatusDictionary:
    name = "dictionary.status"

    def __init__(
        self,
        aliases: Mapping[LanguageCode, Mapping[str, str]],
        allowed_values: Sequence[str],
        fuzzy_threshold: float = 90,
        min_fuzzy_length: int = 5,
    ) -> None:
        self._threshold = fuzzy_threshold
        self._min_fuzzy = min_fuzzy_length
        self._forms: dict[LanguageCode, dict[str, tuple[str, str]]] = {}
        for language, table in aliases.items():
            forms = {_fold(v): (v, v) for v in allowed_values}
            forms.update({_fold(alias): (alias, canonical) for alias, canonical in table.items()})
            self._forms[language] = forms
        self._plain = {
            lang: {_strip_accents(k): v for k, v in forms.items()}
            for lang, forms in self._forms.items()
        }
        self._max_words = max(
            (len(k.split()) for forms in self._forms.values() for k in forms), default=1
        )

    def extract(self, text: str, ctx: ProcessingContext) -> list[Entity]:
        forms = self._forms.get(ctx.language, {})
        plain = self._plain.get(ctx.language, {})
        words = list(_WORD.finditer(text))
        out: list[Entity] = []
        i = 0
        while i < len(words):
            hit = None
            for n in range(min(self._max_words, len(words) - i), 0, -1):
                start, end = words[i].start(), words[i + n - 1].end()
                hit = self._match(text[start:end], forms, plain)
                if hit:
                    surface, canonical, how, score = hit
                    out.append(
                        Entity(
                            type="status",
                            raw=text[start:end],
                            value=canonical,
                            start=start,
                            end=end,
                            extractor=self.name,
                            metadata={"match": how, "score": score, "surface": surface},
                        )
                    )
                    i += n
                    break
            if not hit:
                i += 1
        return out

    def _match(
        self,
        span: str,
        forms: Mapping[str, tuple[str, str]],
        plain: Mapping[str, tuple[str, str]],
    ) -> tuple[str, str, str, float] | None:
        folded = _fold(span)
        if folded in forms:
            return (*forms[folded], "exact", 100.0)
        stripped = _strip_accents(folded)
        if stripped in plain:
            return (*plain[stripped], "normalized", 100.0)
        if len(stripped) < self._min_fuzzy:
            return None
        best: tuple[str, str, str, float] | None = None
        for key, (surface, canonical) in plain.items():
            if key[:1] != stripped[:1] or len(key.split()) != len(stripped.split()):
                continue
            score = fuzz.ratio(stripped, key)
            if score >= self._threshold and (best is None or score > best[3]):
                best = (surface, canonical, "fuzzy", score)
        return best
