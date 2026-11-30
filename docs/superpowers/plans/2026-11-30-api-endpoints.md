# Phase 2c: Layer-0 API Endpoints Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose layer 0 over HTTP: `/v1/detect`, `/v1/normalize`, `/v1/tokenize`, `/v1/process`, `/v1/languages`, plus model checks in `/ready`.

**Spec:** `docs/superpowers/specs/2026-11-30-api-endpoints-design.md`

## Global Constraints

- `app/language/` still imports nothing from FastAPI, settings or `app.use_cases`.
- HTTP schemas live in `app.api.schemas`; they are mapped from contracts, never the contracts themselves.
- Gate: `uv run pytest -q`, `uv run ruff check .`, `uv run mypy src tests` with only the 3 errors that already exist on `main`.
- Branch `phase-2c-api-endpoints`. Commit messages carry no Co-authored-by trailers and no mention of Claude.

## Review Focus

1. Model file missing → app starts, `/ready` 503 naming the failed dependency, the affected endpoints 503.
2. `unsupported` / `uncertain` → 200, `language` null, `tokens` null.
3. Empty text, missing text, text over 10,000 chars → 422.
4. Token offsets in responses are original offsets (`"Hi  there"` → `there` at 4..9).

---

### Task 1: Settings
- [ ] `language_threshold`, `language_floor` (`Field(gt=0, le=1)`); tests for defaults and rejection of 0 and 1.5. Add to `.env.example`.

### Task 2: Capability registry
- [ ] `app/language/capabilities.py`: `Capability` literal, `LANGUAGE_CAPABILITIES` mapping each `SUPPORTED_LANGUAGES` entry to its capabilities. Independence test covers it.

### Task 3: Readiness
- [ ] `ReadinessService(..., static: Mapping[str, DependencyStatus])` merges static entries into the report. Test: a failing static entry → `not_ready`.

### Task 4: Component loading
- [ ] `app/language_services.py`: `LanguageServices(detector, processor, statuses)` and `load_language_services(settings)`. Missing FastText file → detector `None`, `fasttext_model` failed with `FileNotFoundError`; unknown spaCy model → processor `None`, `spacy_models` failed with `OSError`.

### Task 5: `/v1` router
- [ ] `app/api/schemas.py` and `app/api/v1.py` with the five routes and the `get_detector` / `get_processor` dependencies (503 when `None`).
- [ ] Unit tests with fakes for every route and outcome.

### Task 6: Lifespan wiring
- [ ] Lifespan calls `load_language_services`, stores components on `app.state`, passes statuses to `ReadinessService`; app includes the v1 router.
- [ ] Real-model test through `TestClient(create_app())`.

### Task 7: Docs
- [ ] README endpoint list; ROADMAP Phase 2 progress.
