# Training and Evaluation Data Improvement

## Intent

Improve the training signal and make evaluation more discriminating across every currently registered dataset: reservation management in English, French, and Arabic, plus English complaint management. Better data should expose weak intent and entity handling before release.

## Goals

- Add varied training language and harder examples without changing ontology or annotation formats.
- Add evaluation cases that test intent boundaries, corrections and negation, distractor values, incomplete requests, and multiple relevant facts.
- Keep all spans exact, non-overlapping, and normalized according to `docs/annotation-guidelines.md`.
- Keep evaluation examples distinct from training examples and use each file's declared reference time for relative dates.

## Non-goals

- No classifier, extractor, schema, or evaluation-code changes.
- No new intents or entity types.
- No synthetic corruption of labels or invalid examples.

## Approaches

1. Balanced additions across all four language/domain pairs (selected by the agent as the default after no scope preference arrived): broad coverage, with language-specific annotation effort.
2. Reservation-only additions: less work, but leaves complaint evaluation untouched despite the broad request.

## Scope and design calls

- Add a modest, comparable batch of training examples and a smaller batch of challenging eval examples to each pair, adjusted for available intent coverage.
- Reservation cases will include natural phrasing and cases that distinguish create, modify, cancel, check-in, status, availability, policy, and feedback intents where present.
- Complaint cases will vary indirect reporting, multiple symptoms, chronology, and reports that mention an issue without actually submitting a complaint.
- Preserve the schema and version conventions already used by each dataset; increment dataset versions when examples change.
- Validate all edited datasets with the repository's dataset validator and inspect errors before delivery; do not train models as part of this data-only change.

## Constraints

Use the existing annotation guide and schemas. Preserve reference dates, time zones, intent names, and entity types. New evaluation text must not be a rewrite of training text.

## Open to implementation

The builder chooses the exact examples and counts after reviewing current intent/slot balance, with a bias toward underrepresented intents and edge cases rather than uniform padding.
