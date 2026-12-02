# Versioned Use-Case Training Implementation Plan

**Status:** Implemented

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Isolate artifacts by use case and model version, expose idempotent training through REST, and make all model consumers resolve the matching version.

**Architecture:** Add a shared artifact-path and training-fingerprint module. A training service validates configured datasets, reuses an existing version when train data and use-case definition match, otherwise runs classifier and slot training into a generated or requested version. The REST endpoint invokes the same service; packaging, evaluation, and development inference use the same versioned artifact root.

**Tech Stack:** Python, FastAPI, Pydantic, pathlib, existing YAML dataset validation, existing classifier and spaCy slot training.

**Spec:** `docs/superpowers/specs/2026-12-02-versioned-use-case-artifacts-design.md`

## Global Constraints

- Artifacts live at `artifacts/<use_case>/<model_version>/classifiers/<language>/` and `artifacts/<use_case>/<model_version>/slots/<language>/`.
- The optional model version is not the ontology version; generate it when omitted.
- Fingerprints cover train split content for all selected languages and the use-case definition; eval data changes alone do not retrain or create a model version.
- An unchanged fingerprint reuses the existing version, even when a different version was requested.
- Package source selection uses the package's exact `--version`.
- Runtime fallback prefers `settings.model_version`, then the latest valid artifact version.
- Legacy shared artifact paths are not implicitly loaded.

## Review Focus

- Repeated requests with the same train fingerprint return the original version and do not invoke either trainer. (Training service ownership.)
- Changes in train content or use-case definition create a distinct version; eval-only changes do not. (Fingerprint ownership.)
- A requested version colliding with different training inputs must not replace existing artifacts. (Training service ownership.)
- A missing configured version falls back to the latest valid version, while an explicitly configured missing version is reported as unavailable. (Inference ownership.)
- Packaging must fail when any classifier or slot artifact for the exact use-case/version/language is missing. (Packaging ownership.)

---

### Task 1: Shared versioned artifact paths and fingerprints

**Files:**
- Create: `src/app/artifacts.py`
- Modify: `src/app/classification/training.py`
- Modify: `src/app/slots/training.py`
- Modify: classifier and slot training unit tests (when test authoring is in scope)

**Interfaces:**
- `artifact_version_dir(artifacts_dir: Path, use_case_name: str, version: str) -> Path`
- `training_fingerprint(use_case_path: Path, dataset_root: Path, languages: Sequence[str]) -> str`
- `find_artifact_version(artifacts_dir: Path, use_case_name: str, fingerprint: str) -> str | None`
- Generated training output is rooted at `artifact_version_dir(...)/classifiers` and `/slots`.

- [x] Add a shared artifact module and route each trainer's target directory through it.
- [x] Persist the training fingerprint and generated model version in each completed REST-trained version's metadata.
- [x] Preserve per-language atomic staging and publish a completed REST-trained version directory only after both model families succeed.
- [x] Update command help and path descriptions for `--out` to mean the artifacts root.

### Task 2: Idempotent combined training service and REST endpoint

**Files:**
- Create: `src/app/training/service.py`
- Create: `src/app/api/training.py`
- Modify: `src/app/api/schemas.py`
- Modify: `src/app/server.py`
- Modify: classification and slot training modules to expose callable training entry points.

**Interfaces:**
- `run_training(*, settings: Settings, version: str | None, language: str) -> TrainingResult`
- `TrainingResult` carries `version`, `trained`, and artifact metadata.
- `POST /v1/training` accepts optional `version` and language (`en`, `fr`, `all`); use case and dataset roots come from settings and the configured use-case directory.
- Response includes the reused/generated `model_version` and whether training ran.

- [x] Invoke the existing classifier and slot training entry points from a coordinated service while keeping both CLIs usable.
- [x] Validate dataset splits and compute the train-data/use-case fingerprint before running training.
- [x] Reuse the existing version for a matching fingerprint; reject a requested version already bound to different inputs.
- [x] Generate a timestamped model version when omitted and write both model families atomically into that version directory.
- [x] Add and mount `POST /v1/training`; map validation, missing data, and version conflicts to appropriate HTTP errors.

### Task 3: Version-aware package, evaluation, and inference consumers

**Files:**
- Modify: `src/app/packaging/package.py`
- Modify: `src/app/evaluation/__main__.py`
- Modify: `src/app/evaluation/end_to_end.py`
- Modify: `src/app/inference/engine.py`
- Modify: `src/app/inference/store.py`
- Modify: packaging, evaluation, and inference unit tests (when test authoring is in scope)

**Interfaces:**
- Consumers accept the artifact root, use case, and model version, then resolve the exact version directory with `artifact_version_dir`.
- Package building already has `version`; use it to select source artifacts.
- Evaluation accepts an optional `--version`, defaulting to `settings.model_version` or latest available artifact version.
- Direct artifact inference loads a specified version; store fallback selects configured version or latest valid artifact version.

- [x] Update package source paths to include both `use_case.name` and the package version.
- [x] Update end-to-end evaluation paths and add version selection to its CLI.
- [x] Update direct inference artifact paths and fallback version discovery.
- [x] Keep package-based inference behavior unchanged.

### Task 4: Documentation and path references

**Files:**
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-11-30-intent-classification-design.md`
- Modify: `docs/superpowers/specs/2026-11-30-slot-tagger-design.md`
- Modify: `docs/superpowers/specs/2026-12-01-evaluation-packaging-registry-inference-design.md`

- [x] Document `POST /v1/training`, optional/generated versions, and unchanged-input reuse.
- [x] Replace stale shared artifact paths and document versioned artifact paths.
- [x] Record the package build and evaluation commands with version selection.

Verification: affected Python modules compile and `git diff --check` passes. Unit and integration tests were not run.
