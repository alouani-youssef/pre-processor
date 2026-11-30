# Phase 3c: Aggregation, constraint checks and the entity scorecard — design

**Size:** small change, approved in conversation.

## 1. Aggregation: `app.extraction.aggregation.resolve(candidates, precedence=DEFAULT_PRECEDENCE) -> ResolvedEntities`

- **Rank key:** the extractor name (`pattern.reference`, …). For Duckling it is `duckling.<type>`.
  - Default order, best first: `pattern.reference`, `pattern.email`, `pattern.phone`, `pattern.rating`, `dictionary.status`, `duckling.date` = `duckling.time`, `duckling.number`.
  - An unknown key ranks last.
- **Duplicates:** the same `type`, `start`, `end` and `value` from different extractors becomes one entity. The best-ranked one is kept, and `metadata.also_found_by` lists the others.
- **Conflicts:** a candidate whose span overlaps a kept candidate **from another extractor with a strictly better rank** is rejected, with the reason `overlaps <type> '<raw>' (<extractor>)`.
  - Candidates of the same extractor never compete. Duckling's date and time parts, a range and its ends, the number 4 and the time "4 tomorrow" all stay, and the tagger decides.
  - Candidates of equal rank from different extractors both stay (ambiguous).
- **Output:** `ResolvedEntities(entities: list[Entity], rejected: list[RejectedEntity])`, sorted by `start`. `RejectedEntity` holds `entity`, `reason` and `beaten_by: Entity`. Nothing is dropped silently.

## 1b. Two-pass extraction: `app.extraction.candidates.extract_candidates(text, ctx, first, then)` *(added after review)*

- The pattern extractors and the status dictionary run on the text first.
- Then **reference, email, phone and rating spans are blanked with spaces** (same length, so offsets never move), and Duckling reads the blanked text. The `raw` of each Duckling entity is taken back from the original text.
- **Why:** Duckling read "BK-2026-5544 for December 22nd" as one date starting inside the reference. The reference then won the overlap, and the real date was lost (13 booking dates and 19 before/after values on the dataset).
- With blanking, `booking_date` found went from 98.2% to 100%, and no overlap conflicts remain on the dataset.

## 2. Entity-level constraint checks: `app.extraction.constraints.check(entities, definitions, ctx) -> list[Entity]`

- For each entity and each ontology `EntityDefinition` of the same `type`, the violations are stored in `metadata.fits[<entity name>]`, as a list of messages. An empty list means the entity fits.
- Nothing is removed.

| Type | Checks |
|---|---|
| number | `min`, `max`, `integer` |
| date | `not_before`, `not_after` (a date, or `reference_date` = `ctx.reference_time` in `ctx.timezone`), `max_days_ahead`. Ranges check both ends |
| time | `between`, `step_minutes`. Ranges check both ends |
| phone | an invalid number (`metadata.valid == false`), `allowed_regions` |
| reference | `pattern` (full match on the value) |
| rating | `scales` |
| status | the value is in the definition's `allowed_values` |
| person / text | lengths (no extractor produces these yet) |

## 3. Scorecard: `app.evaluation.entities`

- `evaluate(examples, extractors, definitions, then=()) -> EntityReport` is pure and testable with fake extractors. Each example carries its own `ProcessingContext`. `then` holds the second-pass extractors (Duckling).
- **CLI:** `uv run python -m app.evaluation.entities [--split eval|train|all] [--language en|fr|all]`. It builds Duckling, the patterns and the status dictionary from settings and the ontology, and uses each dataset's `reference_time` and `reference_timezone`.
- **Per annotated entity name**, reporting `annotated`, `exact span`, `overlapping`, `found` and `right value`. *Changed after the first run:* the value is judged on every same-type entity touching the span, exact or overlapping. Duckling's spans include "on"/"at", and a date part covers the whole datetime; the slot tagger picks the exact tokens later, and the overlapping entity supplies the value.
  - The annotated type maps to the ontology type; role spans and `person`/`text` are skipped.
  - Value comparison per type:
    - date and time: string equality
    - number: `str()` equality
    - email: lowercase, against the annotated text (the datasets have no `normalized`)
    - reference: uppercase, against the annotated text
    - rating: the annotated bare number against `value.value`
    - phone: `n/a`, because phones are annotated as written ("0612345678"), not in E.164
- It also reports the rejected candidates per reason, and duplicates merged.

## Non-goals

- Slot selection and the role (previous/new) decision (Phase 6).
- A success bar for the scorecard (open decision #1).
- Changing the status aliases (owner undecided).
