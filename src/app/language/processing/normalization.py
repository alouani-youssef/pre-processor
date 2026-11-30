"""Normalization with a per-character offset map (design: 2026-11-30-text-processing-design.md).

Steps: NFC per cluster → straight quotes → whitespace runs to one space (stripped) →
`!`/`?` runs to one char → per-char lowercase copy. The original text is never modified.
"""

import unicodedata

from app.core.contracts import CharSpan, NormalizedText

_QUOTES = {"’": "'", "‘": "'", "“": '"', "”": '"'}
_COLLAPSIBLE = {"!", "?"}

Piece = tuple[str, CharSpan]


def _nfc_clusters(text: str) -> list[Piece]:
    """Group each base char with its combining marks, NFC it, and keep its original span."""
    pieces: list[Piece] = []
    i = 0
    while i < len(text):
        j = i + 1
        while j < len(text) and unicodedata.combining(text[j]):
            j += 1
        composed = unicodedata.normalize("NFC", text[i:j])
        pieces.extend((ch, (i, j)) for ch in composed)
        i = j
    return pieces


def _collapse(pieces: list[Piece]) -> list[Piece]:
    """Whitespace runs → one space; `!`/`?` runs → one char; each output spans its whole run."""
    out: list[Piece] = []
    for ch, span in pieces:
        if ch.isspace():
            ch = " "
        prev = out[-1] if out else None
        if prev and ((ch == " " and prev[0] == " ") or (ch in _COLLAPSIBLE and prev[0] == ch)):
            out[-1] = (prev[0], (prev[1][0], span[1]))
        else:
            out.append((ch, span))
    while out and out[0][0] == " ":
        out.pop(0)
    while out and out[-1][0] == " ":
        out.pop()
    return out


def _lower_char(ch: str) -> str:
    low = ch.lower()
    return low if len(low) == 1 else ch


def normalize(text: str) -> NormalizedText:
    pieces = [(_QUOTES.get(ch, ch), span) for ch, span in _nfc_clusters(text)]
    pieces = _collapse(pieces)
    normalized = "".join(ch for ch, _ in pieces)
    return NormalizedText(
        original=text,
        text=normalized,
        lowered="".join(_lower_char(ch) for ch in normalized),
        spans=[span for _, span in pieces],
    )
