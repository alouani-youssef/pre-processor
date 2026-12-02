# Multi use case evaluation and API

> **Superseded in part (2026-12-02):** inference is now multi-use-case — `POST /v1/parse?model=<use_case>[:<version>]`, a `(use_case, version)` model store and per-use-case `/v1/models`. See `2026-12-02-multi-use-case-inference-design.md`.

**Date:** 2026-12-02  
**Status:** Implemented

## Intent

Make end-to-end evaluation reusable for any use case and expose it over HTTP. Use cases are registered in the repository filesystem under `uses_cases/<name>/`, with a shared `def.yaml` and per-language `train.yaml` and `eval.yaml` files. The reservation directory has been moved to `uses_cases/reservation_management/`. The CLI derives each evaluation dataset path from the selected ontology. `/v1/models` reports models loaded by the inference process and keeps that meaning.

## Design

- Treat `uses_cases/` as the filesystem registry root. Each registered use case is `uses_cases/<name>/def.yaml` plus language directories containing `train.yaml` and `eval.yaml`.
- The existing reservation tree is at `uses_cases/reservation_management/`; active defaults and references use the new root.
- Derive each evaluation dataset from the selected ontology: `<ontology-parent>/<language>/eval.yaml`. The CLI selects a use case under the registry root while retaining an explicit ontology-path override for compatibility.
- Add `POST /v1/evaluate`, taking a registered use-case identifier, optional model version, and optional calibration flag. Resolve the identifier only within `uses_cases/`, use configured artifacts and Duckling settings, and return the same report as the CLI. If no version is supplied, use `MODEL_VERSION` or the latest complete version for that use case. Reject identifiers that escape that directory; return clear client errors for missing ontologies, datasets, or artifacts.
- Keep evaluation separate from `/v1/models`; evaluation runs are not loaded model versions or training jobs.
- Preserve existing CLI options and output format; make its dataset lookup derive from the ontology path.

## Approaches

1. **Filesystem registry under `uses_cases/`; API takes a use-case identifier (recommended).** Uses `uses_cases/<name>/def.yaml` and per-language `train.yaml`/`eval.yaml`, and avoids exposing arbitrary server paths.
2. **API takes an explicit ontology path.** More flexible for operators but makes server filesystem paths part of the public contract.
3. **Register use-case dataset roots in settings.** Explicit configuration, but adds configuration work for each use case and duplicates the existing directory layout.

## Scope and constraints

Evaluation is synchronous and uses the process-configured artifacts and Duckling service. The evaluation endpoint does not queue jobs or change inference loading; `/v1/models` continues to list loaded models only. `POST /v1/training` is a separate synchronous endpoint. `uses_cases/` is the registry root and identifiers are immediate child directory names.

## Acceptance

- CLI evaluation with a registered non-reservation use case loads eval datasets from that use case's directory tree.
- `POST /v1/evaluate` returns the evaluation report for a valid use case and meaningful client errors for invalid inputs.
- `/v1/models` continues to list only loaded model versions.
