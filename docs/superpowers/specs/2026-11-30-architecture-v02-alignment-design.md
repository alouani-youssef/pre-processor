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
  - `none` is a **built-in** intent: every use case gets it automatically (`UseCase.intents` always contains it). Declaring it in the YAML, or giving it slots, is a load error.
  - slots gain `accepted_labels`: a slot may be filled from a message-level label when no accepted entity supplies a value (entity first, label as fallback)
  - `thresholds` are added: `language`, `intent` and `slot`, each in [0, 1], with defaults
  - an optional `description` is added on entities and labels
  - `aliases` (per language, surface form → canonical value) is added on `status` entities, and each value must be in `allowed_values`
- **Contracts:** `SlotValue` gains `confidence: float | None` in [0, 1], `reason: str | None` and `rejected: list[RejectedCandidate]`. Each `RejectedCandidate` holds the value, the span, the confidence and the reason.
- **`number` open bounds:** the normalized value is an integer **or** an open bound, written `{"min": 7}` for ">6" and `{"min": 10}` for ">=10". Constraint checks apply to the bound.
- **Ontology YAML is rewritten into the architecture's format:**
  - `languages: [en, fr]`
  - the `none` intent is removed from `intents` (it is built in)
  - rating: see **Feedback rating** below
  - the free-form `validation` / `normalization` / `value_type` / `normalized_type` blocks are removed. Their rules become `constraints` where a key exists; otherwise the type's normalizer already implies them.
  - `previous_value` / `new_value` are removed as entities (`typed_union`) and exist only as role slots, which they already are
  - the EN/FR status aliases are kept; the AR aliases are dropped
  - constraints: `party_size` `{min: 1, max: 50, integer: true}`, `booking_reference` `{pattern: ^[A-Za-z0-9-]+$}`, `phone` `{default_region: MA}` (no `allowed_regions`; see Phones); slot-level `reservation.create.party_size` `{max: 20}` and `feedback.submit.booking_date` `{not_after: reference_date}` (the ARCHITECTURE §4 example)
- ROADMAP: Phase 1.5 is marked done, and Phase 4 / data work notes that the datasets store ratings as a bare number where they should be `{value, scale}`.

## Feedback rating

Owner decision: a mix of extraction and classification.

- **Entity `stated_rating`** (`type: rating`, `extractor_hint: pattern`, `constraints: {scales: [5, 10]}`): an explicit rating written by the customer ("4/5", "5 étoiles", "10/10"), normalized to `{value, scale}`.
- **Label `feedback_rating`** (`allowed_values: ["1", "2", "3", "4", "5"]`): predicted from the whole message by a text classifier (Phase 5, like `policy_topic`), so a rating exists even when none is written.
- **Slot `feedback_rating`** (`feedback.submit`): `accepted_entities: [stated_rating]`, `accepted_labels: [feedback_rating]`. An explicit rating wins, converted to the 1–5 scale (`round_half_up(value * 5 / scale)`, clamped to 1–5); otherwise the classifier's label fills it. The conversion runs in Phase 6; this phase only declares it.
- Data work: annotate a `feedback_rating` label (1–5) on every `feedback.submit` example, and rename explicit rating spans to `stated_rating`.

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
- `none` is a built-in intent (owner).
- Feedback rating: explicit rating first, classifier otherwise (owner).
- Approach 1 (owner).
- Phones: international, normalized to E.164 (owner).

## Calls made here (correct if wrong)

- Rating classes 1–5; /10 ratings halved and rounded half up.
- Placeholder thresholds: `language: 0.80`, `intent: 0.50`, `slot: 0.50`.
- Open-bound shape for numbers: `{"min": N}`.
- Constraint values listed above. `max: 50` for party size is a guess.
- Typed constraint models (one per type), each with `extra="forbid"`, chosen from the entity's type, rather than one dict validated by key lists.
- The `date` constraint values `not_before` / `not_after` accept an ISO date or the literal `reference_date`.

## Left to the builder

- Exact module layout for the constraint models.
- Test breakdown. Every rule above gets a failing-case test.
