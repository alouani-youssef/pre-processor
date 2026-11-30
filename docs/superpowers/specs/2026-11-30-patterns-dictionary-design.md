# Phase 3b: Pattern and dictionary extractors — design

**Size:** small change. Approved in conversation after a plain-language walkthrough.

## Goals

Five extractors under `app.extraction`. Each one:
- implements `EntityExtractor` (`name`, `extract(text, ctx) -> list[Entity]`)
- takes its configuration in its constructor
- works on the **original text**, so offsets are original offsets
- does not depend on settings, FastAPI or the ontology loader

| Extractor (`name`) | Finds | `value` | `metadata` |
|---|---|---|---|
| `pattern.reference` | `REF-33214`, `BK-2026-1042` (an uppercase 2–4 letter prefix, or `ref`/`bk`/`res` in any case, then dash-separated digits). Plain 4–10 digit runs only after a cue word: EN `reference`, `ref`, `booking`, `confirmation`, `#`; FR `réf`, `référence`, `réservation`, `dossier`, `numéro`, `n°` | uppercase | `form: prefixed \| cued` |
| `pattern.email` | `local@domain.tld` | lowercase | — |
| `pattern.phone` | a run of digits with `+ ( ) . - space`, holding 7–15 digits. It must not start right after a letter, a dash or a `+`, and must not look like an ISO date | E.164 from `phonenumbers` (`default_region`, default `MA`). Unparsable → `None` | `valid: bool` (`is_valid_number`), `region` |
| `pattern.rating` | `N/M`, `N out of M`, `N sur M`, each optionally followed by stars/étoiles; or `N star(s)` / `N étoile(s)`. `N` may be a decimal with `.` or `,`. Never followed by `/digit` (a date) | `{value, scale}`. Stars with no `M` give scale 5. An integral `value` is an `int` | — |
| `dictionary.status` | surface forms: the aliases for `ctx.language`, plus the canonical values themselves, multi-word included | canonical value | `match: exact \| normalized \| fuzzy`, `score`, `surface` |

## Status matching

- Candidates are runs of 1 to N consecutive words, where N is the longest alias in words. Words match `\w+(?:['’]\w+)*`, and the text between them is the original slice.
- Comparisons ignore case and treat `’` as `'`.
  1. **exact:** the casefolded text matches.
  2. **normalized:** the text matches once accents are also removed (NFKD, combining marks dropped).
  3. **fuzzy:** RapidFuzz `ratio` ≥ 90 on the normalized forms. The text must be at least 5 characters long, and its first letter must match the alias's.
- The longest match wins, scanning left to right. Matches from this extractor never overlap.

## Non-goals

- Overlaps with Duckling or other extractors, and precedence between them (3c).
- Constraint checks (3c).
- Fixing the dataset.

## Acceptance

Two levels of tests:
- Unit tests per extractor.
- A dataset check over the EN/FR train and eval files. For each annotated `booking_reference`, `email`, `phone`, `feedback_rating`/`stated_rating` and `reservation_status` span, an entity of the matching type must sit at **exactly** the annotated offsets, in ≥ 95% of the spans of each type. Phone spans with fewer than 7 digits are excluded as known annotation errors (`"7"`).
