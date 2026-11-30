# Phase 1.5: Architecture v0.2 alignment — design

**Size:** small change (schema, contracts, ontology file, tests). No new layers.

## Intent

Bring the ontology schema, the contracts and `use_cases/reservation_management.yaml` in line with ARCHITECTURE.md / TECHNICAL_SPECS v0.2, so later phases (extractors, classifiers, tagger) build on one validated ontology. It also repairs `main`: commit `8e1348c` rewrote the YAML in a shape the schema rejects, so the file no longer loads and 3 loader tests fail.

## Goals

- The ontology file loads and every loader test passes.
- **Ontology schema** (`app.core.contracts.use_case`):
  - the `rating` type is added to `EntityType`
  - `constraints` are added on entities and on slots. The allowed keys are checked per type (ARCHITECTURE §4 table), and an unknown key is a configuration error.
  - a slot's constraint keys must be valid for the type of every entity it accepts, and numeric bounds (`min`/`max`, `max_length`, `max_days_ahead`, `max_tokens`) may only tighten the entity's bounds, never loosen them
  - `none` is accepted as a special intent name, outside the `domain.action` pattern
  - `thresholds` are added: `language`, `intent` and `slot`, each in [0, 1], with defaults
  - an optional `description` is added on entities and labels
  - `aliases` (per language, surface form → canonical value) is added on `status` entities, and each value must be in `allowed_values`
- **Contracts:** `SlotValue` gains `confidence: float | None` in [0, 1], `reason: str | None` and `rejected: list[RejectedCandidate]`. Each `RejectedCandidate` holds the value, the span, the confidence and the reason.
- **`number` open bounds:** the normalized value is an integer **or** an open bound, written `{"min": 7}` for ">6" and `{"min": 10}` for ">=10". Constraint checks apply to the bound.
- **Ontology YAML is rewritten into the architecture's format:**
  - `languages: [en, fr]`
  - the `none` intent is kept
  - `feedback_rating` becomes `type: rating` with `constraints: { scales: [5, 10] }`
  - the free-form `validation` / `normalization` / `value_type` / `normalized_type` blocks are removed. Their rules become `constraints` where a key exists; otherwise the type's normalizer already implies them.
  - `previous_value` / `new_value` are removed as entities (`typed_union`) and exist only as role slots, which they already are
  - the EN/FR status aliases are kept; the AR aliases are dropped
  - constraints: `party_size` `{min: 1, max: 50, integer: true}`, `booking_reference` `{pattern: ^[A-Za-z0-9-]+$}`, `phone` `{default_region: MA}` (no `allowed_regions`; see Phones); slot-level `reservation.create.party_size` `{max: 20}` and `feedback.submit.booking_date` `{not_after: reference_date}` (the ARCHITECTURE §4 example)
- ROADMAP: Phase 1.5 is marked done, and Phase 4 / data work notes that the datasets store ratings as a bare number where they should be `{value, scale}`.

## Phones

- Phones from any country are accepted. No `allowed_regions` is set in this ontology.
- The normalized value is always **E.164** (`+212612345678`). This is fixed for the `phone` type, not configurable.
- `default_region` is used only to parse numbers written without a `+` country code (`0612345678` → `+212612345678`).
- A number that cannot be parsed into a valid E.164 number is a candidate that breaks the entity constraints (checked from Phase 3 with `phonenumbers`).
- Data issues for the data work: phone spans `"7"` and `555-9021`; US numbers without `+1` (`415.555.0182`) will not normalize under `MA`.

## Non-goals

- Arabic. `use_cases/ar/` stays on disk, unloaded. EN/FR first.
- Fixing the dataset files: the rating format, and `'>6'` / `'>=10'` written as strings. Both belong to Phase 4 or the data work.
- Any extractor, normalizer or constraint *evaluation* at runtime. This phase only declares and validates the configuration; the checks run from Phase 3.
- Calibrating the thresholds. The defaults are placeholders until Phase 7.

## Anti-goals

- A loose schema that accepts unknown keys. Typos must fail at load time.
- Two sources of truth for value rules (free-form blocks *and* `constraints`).

## Approaches

1. **Strict schema, rewrite the YAML** — *picked.* Keeps the architecture's guarantee that unknown keys are errors, with one place for the rules.
2. Loose schema that accepts the free-form blocks as opaque metadata. Quick, but typos load silently and the rules drift apart.
3. Typed `constraints` plus a free `metadata` field. Keeps the old blocks, but still gives two sources of truth.

## Decided

- EN/FR only (owner).
- `none` is a special intent name (owner).
- Approach 1 (owner).
- Phones: international, normalized to E.164 (owner).

## Calls made here (correct if wrong)

- Placeholder thresholds: `language: 0.80`, `intent: 0.50`, `slot: 0.50`.
- Open-bound shape for numbers: `{"min": N}`.
- Constraint values listed above. `max: 50` for party size is a guess.
- Typed constraint models (one per type), each with `extra="forbid"`, chosen from the entity's type, rather than one dict validated by key lists.
- The `date` constraint values `not_before` / `not_after` accept an ISO date or the literal `reference_date`.

## Left to the builder

- Exact module layout for the constraint models.
- Test breakdown. Every rule above gets a failing-case test.
