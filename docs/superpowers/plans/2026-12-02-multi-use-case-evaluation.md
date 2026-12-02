# Multi Use Case Evaluation Implementation Plan

> **Superseded in part (2026-12-02):** inference is now multi-use-case — `POST /v1/parse?model=<use_case>[:<version>]`, a `(use_case, version)` model store and per-use-case `/v1/models`. See `2026-12-02-multi-use-case-inference-design.md`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Register use cases under `uses_cases/`, make eval dataset lookup follow the selected use case, and expose a synchronous evaluation endpoint.

**Architecture:** The filesystem directory `uses_cases/<name>/` is the registry, with `def.yaml` and language folders containing train/eval datasets. CLI and API evaluation share the existing evaluation runner. The API resolves a child use-case name inside the registry and uses configured artifacts and Duckling service; `/v1/models` remains unchanged.

**Tech Stack:** Python 3.12, FastAPI, Pydantic, PyYAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-multi-use-case-evaluation-design.md`

## Global Constraints

- Evaluation runs synchronously and uses configured artifacts and Duckling.
- Only immediate child directory names under `uses_cases/` are registered identifiers.
- `/v1/models` continues to list loaded model versions only.
- Preserve existing CLI options and evaluation report format.

## Review Focus

- Unknown and traversal use-case identifiers must not resolve outside `uses_cases/`.
- Missing ontology, language dataset, or model artifacts should surface as useful API errors.
- Existing training and dataset commands must keep working after the tree migration.
- Evaluating a registered use case must never use reservation datasets by accident.
- Eval API work must not modify inference model-store behavior or `/v1/models`.

---

### Task 1: Move use-case registry and update references

**Files:**
- Move: `use_cases/reservation/` to `uses_cases/reservation_management/`
- Modify: `src/settings/envs.py`, CLI defaults in datasets/classification/slots/packaging, README and current architecture/spec references, and tests/helpers that point at the old root

- [x] Move the existing registry tree to `uses_cases/` and update active defaults and documentation to the new path.
- [x] Search for remaining active `use_cases/` filesystem references; update them to `uses_cases/` while retaining references that describe the Python package `app.use_cases`.
- [x] Confirm file contents in the moved tree are unchanged.

### Task 2: Derive eval datasets from the selected ontology

**Files:**
- Modify: `src/app/evaluation/__main__.py`
- Modify: `src/app/evaluation/end_to_end.py` only if a shared path helper belongs there

- [x] Replace the reservation-specific path with `args.use_case.parent / lang / "eval.yaml"`.
- [x] Keep report output and CLI flags unchanged.

### Task 3: Add the evaluation API

**Files:**
- Modify: `src/app/api/schemas.py`
- Modify: `src/app/api/v1.py`
- Modify: `src/app/app.py` lifespan only if shared Duckling/client dependencies need to be exposed

- [x] Add request fields for registered use-case name, optional model version, and optional calibration flag.
- [x] Add `POST /v1/evaluate`; validate the identifier as a direct child name, load `<registry>/<name>/def.yaml`, derive eval paths from it, resolve the selected artifact version, build the extractor with configured Duckling settings, and return the standard report.
- [x] Map expected invalid input, missing files, and model loading failures to useful 4xx responses.
- [x] Keep `/v1/models` unchanged.

### Task 4: Review behavior and documentation

**Files:**
- Modify: `README.md` and API docs if present

- [x] Document the registry tree, eval CLI behavior, and `POST /v1/evaluate` request/response shape.
- [x] Review changed references and implementation against the approved spec.

Verification note: source compilation and `git diff --check` passed. Tests were not run per workspace instructions.

