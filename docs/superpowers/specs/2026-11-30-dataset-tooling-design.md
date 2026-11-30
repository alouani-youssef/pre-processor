# Phase 4: Dataset tooling — design

**Size:** small project. The data itself was cleaned beforehand (v1.5, `docs/data/2026-11-30-annotation-fixes.md`). This phase makes sure regressions are caught.

## 1. Validator: `app.datasets.validation`

`validate(raw: dict, use_case: UseCase) -> list[Issue]` collects every problem instead of stopping at the first. `Issue(severity: "error" | "warning", code, example_id | None, message)`.

| Code | Severity | Rule |
|---|---|---|
| `structure` | error | the file is a `dataset:` mapping; `examples` is a list of mappings with string `id`, `intent` and `text`; `entities` is a list; each annotation has a string `type` and `value`. The validator never raises on malformed input *(added after review)* |
| `missing_file` | error | every expected `<language>/<name>_<split>.yaml` exists *(added after review)* |
| `header` | error | `language`, `reference_time` and `reference_timezone` are present; `version` is a non-empty string; `language` is one of the use case's languages; `entity_schema` is a mapping whose `name` equals the use case's name |
| `schema_version` | warning | `entity_schema.version` differs from the use case's version |
| `duplicate_id` | error | example ids are unique within a file |
| `unknown_intent` | error | the intent is declared (`none` is built in) |
| `undeclared_type` | error | the type is an entity, a label, or a role slot (one that `accepts_roles`) |
| `missing_offsets` | error | entity and role annotations carry `start`/`end` |
| `label_offsets` | error | labels carry no `start`/`end` |
| `bad_offsets` | error | `start`/`end` are integers with `0 <= start < end <= len(text)` *(added after review)* |
| `span_mismatch` | error | `text[start:end] == value` |
| `overlap` | error | no two spans overlap |
| `normalized` | error | the format follows guidelines §4, per type (see below) |
| `label_value` | error | a label's value (or its `normalized`) is in its `allowed_values` |
| `none_with_entities` | warning | `intent: none` carries no annotations |
| `duplicate_text` | warning | the same text appears twice in a file |

**`normalized` formats:**
- number: an `int`, or `{min: int}`
- date: a real calendar date `YYYY-MM-DD`, or `{from, to}` with `from <= to` (either end may be null)
- time: `HH:MM`, or `{from, to}` (may cross midnight)
- rating: `{value, scale}` with `scale >= 1` and `0 <= value <= scale`
- status: one of `allowed_values`
- email: equals the lowercased value
- reference: equals the uppercased value
- phone: E.164
- person/text: absent (a warning when present)
- role slots: absent, or the format of the type named by the example's `modification_field` label(s); without a label, of any type the slot accepts. Email and reference values must match their span

**Across files:** `validate_split(train, eval) -> list[Issue]` reports an **error** (`train_eval_overlap`) for any message text present in both.

## 2. Coverage report: `app.datasets.report`

`coverage(raw, use_case) -> Coverage`, holding:
- examples per intent
- examples per (intent, slot): an example counts once when it annotates any entity or label the slot accepts (role slots count under their own name)
- `shortfalls` against the targets in ROADMAP "Data work":
  - training: ≥ 40 per intent (except `none`), each slot ≥ 15 per intent
  - eval: ≥ 20 per intent
  - `none`: 30–50 in training

Shortfalls are informational. They never block.

## 3. Immutable versions in Postgres: `app.datasets.registry`

Two tables, created by an Alembic migration:
- **`datasets`**: `id`, `name`, `language`, `split`, `created_at`; unique on (`name`, `language`, `split`).
- **`dataset_versions`**: `id`, `dataset_id` → `datasets`, `version` (the file's `version`), `checksum` (the SHA-256 of the file bytes), `example_count`, `entity_schema_version`, `report` (JSON: issue counts and coverage), `created_at`.
  - unique on (`dataset_id`, `checksum`) and on (`dataset_id`, `version`)

`register(session, *, name, language, split, version, checksum, example_count, entity_schema_version, report) -> DatasetVersion`. The stored `report` holds the issue counts and `coverage.as_json()`. The checksum is computed from the exact bytes that were parsed.
- The same file content returns the existing record, so registering is idempotent.
- The same `version` label with different content raises `DatasetVersionConflict`: bump the version.
- Rows are only ever inserted, never updated.
- If two registrations race and the insert hits a unique constraint, the transaction rolls back and the check runs again *(added after review)*.

## 4. CLI: `uv run python -m app.datasets {validate|report|register} [--split] [--language]`

- `validate` prints the issues grouped by code, and exits 1 on any error.
- `report` prints the coverage table and its shortfalls.
- `register` validates first, refuses when there are errors, and records the version.

## Non-goals

- `training_examples` / `entity_annotations` tables (spec §9.1). The YAML file stays the source of truth, tied to its version by the checksum. They come with training (Phase 5) if needed.
- Checking that relative dates are resolved correctly against `reference_time`. That needs Duckling; the entity scorecard covers it.
