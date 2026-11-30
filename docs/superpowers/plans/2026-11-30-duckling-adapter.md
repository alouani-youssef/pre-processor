# Phase 3a: Duckling Adapter Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans.

**Goal:** `app.extraction.duckling.DucklingExtractor`, as specified in the design.

**Spec:** `docs/superpowers/specs/2026-11-30-duckling-adapter-design.md`

## Global Constraints

- No `settings`, `fastapi` or `app.use_cases` imports under `app/extraction/`. Add it to the independence test.
- Unit tests use `httpx.MockTransport` with recorded Duckling responses. Live tests are marked `integration`.
- Gate: pytest, ruff, and mypy with only the 3 errors that already exist on `main`.

## Review Focus

1. **A number inside a time expression** ("for 4 tomorrow") → the number `4` is still a candidate. → `test_number_survives_overlapping_time`.
2. **A Duckling timeout or 500** → `ExternalServiceError`, never `[]`. → `test_http_error_raises`, `test_timeout_raises`.
3. **An open-ended interval** ("after 8 PM") → `{"from": "20:00", "to": null}`, with no crash. → `test_open_interval`.
4. **A reference time near midnight in `Africa/Casablanca`** → the date comes from the local ISO string, not from UTC. → `test_date_uses_local_time`.
5. **Text with accents or emoji before the entity** → offsets still slice the original. → `test_offsets_slice_original`.

### Task 1: Value mapping (pure functions, no HTTP)

`app/extraction/duckling/mapping.py`: `to_entities(item: dict[str, Any], text: str) -> list[Entity]`, covering every row of the design table. Tests: `tests/unit/extraction/test_duckling_mapping.py`, built from recorded Duckling JSON.

### Task 2: Extractor (HTTP, per-dimension calls, errors, interval ends)

`app/extraction/duckling/extractor.py`: `DucklingExtractor`, plus `split_interval(body: str, language) -> list[tuple[int, int, int, int]]` (candidate left and right ranges inside `body`). Tests: `tests/unit/extraction/test_duckling_extractor.py`, using a MockTransport that dispatches on `dims`. Live checks go in `tests/integration/test_duckling_live.py`.
