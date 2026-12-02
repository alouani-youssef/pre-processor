# Phase 7 & 8: Evaluation, Packaging, Registry & Inference API

> **Superseded in part (2026-12-02):** inference is now multi-use-case — `POST /v1/parse?model=<use_case>[:<version>]`, a `(use_case, version)` model store and per-use-case `/v1/models`. See `2026-12-02-multi-use-case-inference-design.md`.

**Date:** 2026-12-01  
**Status:** Approved for implementation

## Overview

Phase 7 closes the training-to-deployment loop (end-to-end evaluation, threshold calibration, immutable model packaging, and PostgreSQL model registry with publish/rollback). Phase 8 exposes the full 6-layer NLU pipeline through the unified `/v1/parse` inference API (`TECHNICAL_SPECS.md` §7–9).

## Phase 7: Evaluation, Packaging & Registry

### 1. End-to-End Evaluation & Threshold Calibration (`app.evaluation`)

- **`app.evaluation.end_to_end`**:
  - Evaluates the full pipeline per language (`en`, `fr`) against eval datasets:
    - Intent classification: overall accuracy, base-sentence accuracy, macro F1, per-intent precision/recall/F1, `none` out-of-scope accuracy, and in-scope false-rejection rate.
    - Label classification: `policy_topic` accuracy (on `policy.inquiry`), `feedback_rating` accuracy (on `feedback.submit`, with explicit rating winning over classifier fallback), and `modification_field` accuracy (derived from resolved role slots).
    - Slot tagging & resolution: per-slot and overall exact-span F1 and end-to-end normalized-value accuracy.
  - Supports injected extractors / Duckling URL so unit tests run offline with deterministic extractors.
- **`app.evaluation.calibration`**:
  - Sweeps intent (`none`) confidence thresholds in `[0.20, 0.90]` (step `0.05`) to balance out-of-scope (`none`) precision/recall with in-scope false-rejection rate (maximizing macro F1 across all classes including `none`, or minimizing false rejections subject to `none` recall).
  - Sweeps slot confidence thresholds in `[0.20, 0.85]` (step `0.05`) to maximize end-to-end slot value F1.
  - Reports language detection accuracy and uncertainty rate at the configured language threshold.
- **CLI**: `python -m app.evaluation --use-case ... --artifacts ... --duckling-url ... --output ...`

### 2. Immutable Model Packaging (`app.packaging`)

- Layout under `<packages_dir>/<use_case>/<version>/` (`TECHNICAL_SPECS.md` §7.5):
  ```
  <version>/
  ├── manifest.json          # version, use_case, ontology_version, languages, created_at, files: {rel_path: {sha256, size_bytes}}
  ├── ontology.json          # UseCase snapshot
  ├── preprocessing.json     # fasttext_model, spacy_models, language_threshold, language_floor
  ├── extraction-rules.json  # precedence, blanked_types, entity definitions
  ├── intent-model/
  │   └── <lang>/
  │       ├── intent.joblib
  │       ├── policy_topic.joblib
  │       └── feedback_rating.joblib
  ├── slot-model/
  │   └── <lang>/
  │       └── model/...      # spaCy spancat directory
  ├── evaluation.json        # evaluation & calibration report
  └── metadata.json          # calibrated thresholds, training/artifact provenance
  ```
- **Immutability & Verification**:
  - `build_package(...)` refuses to overwrite an existing version directory.
  - `verify_package(package_dir)` recomputes SHA-256 for every file listed in `manifest.json` and ensures no missing or tampered files.

### 3. Model Registry & Deployments (`app.persistence` + `app.registry`)

- **Database tables** (Alembic migration + SQLAlchemy ORM):
  - `model_versions`: `id`, `use_case`, `version`, `ontology_version`, `package_path`, `checksum` (SHA-256 of `manifest.json`), `metadata_json`, `evaluation_json`, `created_at`. Unique `(use_case, version)`.
  - `model_artifacts`: `id`, `model_version_id` (FK), `relative_path`, `checksum`, `size_bytes`, `created_at`.
  - `deployments`: `id`, `use_case`, `environment`, `model_version_id` (FK), `previous_deployment_id` (nullable FK), `active` (bool), `deployed_by`, `deployed_at`.
- **Operations (`app.registry`)**:
  - `register_package(session, package_dir)` — verifies package checksums, inserts immutable `ModelVersion` and `ModelArtifact` rows.
  - `publish(session, use_case, version, environment="default", deployed_by="cli")` — atomically deactivates previous active deployment and creates a new active `Deployment` referencing the `ModelVersion`.
  - `rollback(session, use_case, environment="default", target_version=None, deployed_by="cli")` — creates a new active `Deployment` pointing to `previous_deployment.model_version_id` (or `target_version`).
  - `get_active_deployment(session, use_case, environment="default")` — returns the active `Deployment` and its `ModelVersion`.
- **CLI**: `python -m app.registry register|publish|rollback|list ...`

## Phase 8: Inference API (`app.inference` + `app.api`)

### 1. Inference Engine (`app.inference.engine`)

- `InferenceEngine.from_package(package_dir, language_detector, duckling_url, ...)` (and `from_artifacts(...)` fallback when no packaged version exists):
  - Layer 0: detects language via `LanguageDetector` unless `request.language` is provided. If `detection.language is None`, returns early with empty intents/entities/slots/labels.
  - Layers 1–2: builds `ProcessingContext`, runs `extract_candidates` -> `resolve` -> `check` (constraints).
  - Layer 3: runs `IntentClassifier.predict(text, ctx)` with the package's calibrated intent threshold. Runs `policy_topic` (for `policy.inquiry`) and `feedback_rating` (for `feedback.submit`, with `explicit_rating` taking precedence).
  - Layers 4–5: if `intent` is present, runs spaCy `tag(...)` and `resolve_slots(...)` with the package's calibrated slot threshold; merges derived `modification_field` labels.
  - Applies `InferenceOptions` (`include_entities`, `include_intents`, `include_slots`) and records `processing_time_ms` and `model_version` in `ResponseMetadata`.

### 2. Model Store & Version Selection (`app.inference.store`)

- `ModelStore` manages loaded `InferenceEngine` instances by version string (`dict[str, InferenceEngine]`) and tracks `active_version`.
- At FastAPI startup (`lifespan`), loads packages from `settings.packages_dir` (selecting `settings.model_version`, active DB deployment if available, or latest valid package; falling back to `artifacts_dir` + `use_case_path` as `"dev"` if no packages exist).

### 3. HTTP Endpoints (`app.api.v1` & `app.api.schemas`)

Development artifact fallback resolves `artifacts_dir/<use_case>/<model_version>/`. It prefers the configured model version, otherwise selecting the latest complete artifact version for the active use case.

- `POST /v1/training` synchronously trains a registered use case's classifier and slot models together. The body accepts `use_case`, optional `language` (`all`, `en`, or `fr`, default `all`), and optional model `version`. An omitted version is generated. The service fingerprints the use-case definition and selected train splits; an unchanged fingerprint returns the existing version with `trained: false`, even if a different version was requested. Eval data changes alone do not trigger training. Success returns `model_version`, `trained`, and `training_fingerprint`. Slot training requires Duckling.

- `POST /v1/parse`:
  - Accepts `ParseRequest` (public schema matching `TECHNICAL_SPECS.md` §8.1: `text`, optional `language`, `reference_time`, `timezone`, `options`, and optional `model_version` in body or `?model_version=` query parameter).
  - Returns `ParseResponse` (public schema matching `TECHNICAL_SPECS.md` §8.2: `text`, `language`, `intent`, `intents`, `entities`, `slots`, `labels`, `missing_slots`, `metadata`).
  - Returns `404` if a requested `model_version` is not found; `503` if the inference engine or language detector is unavailable.
- `GET /v1/models`:
  - Returns `ModelsResponse` with `active_version` and `versions` metadata.
