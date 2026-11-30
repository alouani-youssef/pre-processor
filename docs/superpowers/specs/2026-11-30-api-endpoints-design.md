# Phase 2c: Layer-0 API endpoints — design

**Size:** small change. Wires the Phase 2a detector and the Phase 2b text processor into the app and exposes them over HTTP. No new language logic.

## Intent

Phases 2a and 2b built `app.language.detection` and `app.language.processing` but exposed nothing: the API had only `/health` and `/ready`. This phase makes layer 0 callable, and makes a missing model visible.

## Goals

- **Settings:** `language_threshold` (default 0.80) and `language_floor` (default 0.30), both in `(0, 1]`. `fasttext_model_path` and `spacy_models` already exist.
- **Startup:** the lifespan builds one `FastTextDetector` and one `TextProcessor`, and loads every spaCy model eagerly, so the first request is not slow and a missing model shows in `/ready`. A missing model never blocks startup (same rule as Postgres and Duckling): the component is `None` and the failure is logged.
- **Language policy:** the engine detects the language itself (owner); no endpoint accepts a `language` field.
- **Requests:** every `POST` takes `{"text": str}`, 1 to 10,000 characters. Anything else → 422.
- **HTTP schemas** live in `app.api.schemas`, mapped from the contracts (TECHNICAL_SPECS §8: internal outputs are not coupled to HTTP serialization).
- **Endpoints:**

  | Endpoint | Response (200) |
  | --- | --- |
  | `POST /v1/detect` | `{status, language, confidence, candidates: [{code, confidence}]}` |
  | `POST /v1/normalize` | `{original, text, lowered, spans: [[start, end], …]}`. Language-independent: no detection. |
  | `POST /v1/tokenize` | `{detection, tokens}`; `tokens` is `null` unless `detection.status == "detected"` |
  | `POST /v1/process` | `{detection, normalized, tokens}`; `normalized` always; `tokens` `null` unless detected |
  | `GET /v1/languages` | `{languages: [{code, capabilities: ["detection", "normalization", "tokenization"]}]}` |

  - `unsupported` and `uncertain` are answers, not errors: 200, with `tokens: null`. The engine never tokenizes with a guessed language.
  - A needed component that failed to load → 503 `{"detail": "language model unavailable"}` (detector) or `"tokenizer unavailable"`. No file paths in the detail.
- **Capability registry** `app.language.capabilities`: which capability each supported language has. `/v1/languages` reads it.
- **`/ready`** gains `fasttext_model` and `spacy_models` dependencies (ok, or `ok: false` with the error class). Any failure → `not_ready` (503).
- **Tests:** route unit tests with fake components (each status, 422, 503); readiness unit test for the static entries; loader tests (missing FastText file, unknown spaCy model); one test that runs the real models through the app's lifespan.

## Non-goals

- The caller-supplied `language` override.
- Per-use-case thresholds: the settings value applies until use cases carry one.
- Authentication, rate limiting.

## Calls made here

- 10,000-character cap: messages are short; the cap bounds CPU per request.
- The routes are sync, so FastText and spaCy run in FastAPI's thread pool, off the event loop.
- spaCy models load at startup (~0.4 s each), not lazily.
