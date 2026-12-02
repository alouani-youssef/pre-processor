# Multi-use-case, multi-version inference — design

Date: 2026-12-02
Status: accepted

## Problem

Training already isolates models per use case and version
(`artifacts/<use_case>/<version>/`), but the server loaded exactly one use case
(`USE_CASE_PATH`) and keyed its model store by version only. A second use case could be
trained but never served, and a newly trained version only appeared after a restart.

## Decisions

1. **A model is identified by `(use_case, version)`.** The model store, the parse route,
   `/v1/models` and readiness all use this pair.
2. **One identifier per use case.** The folder under `USE_CASES_DIR` must equal the
   `name:` in its `def.yaml` (e.g. `uses_cases/reservation_management/def.yaml`).
   Folders whose name differs, or that have no `def.yaml`, are not discovered. Training,
   evaluation and inference all take that same name.
3. **One model reference.** Inference is `POST /v1/parse?model=<use_case>[:<version>]`,
   like a Docker image tag: the model name is the use case name and `:<version>` is
   optional. References are normalized: `<use_case>` becomes `<use_case>:latest`, and the
   reserved tag `latest` resolves to the active version (training refuses `latest` as a
   version). The parse response returns the resolved reference in `metadata.model`. `model` is required; `model_version` is no
   longer accepted in the body, so there is a single way to select a model.
4. **Lazy loading with a bound.** At startup each discovered use case loads only its
   *active* version. Any other version is loaded on first request and kept in an LRU cache
   of `MAX_LOADED_VERSIONS` inactive engines (default 4). Active engines are never evicted.

## Model discovery

For each use case, available versions come from two sources:

- `packages/<use_case>/<version>/` with a `manifest.json` (verified on load), and
- `artifacts/<use_case>/<version>/` with a `training.json` and complete model files for at
  least one language (only those languages are served).

A package wins over an artifact directory with the same version.

## Active version resolution (per use case)

1. `MODEL_VERSIONS` pin (JSON map, e.g. `{"reservation_management": "v1.0.0"}`);
2. the active deployment in the registry database;
3. otherwise: the newest package, or if there are none, the artifact version covering the
   most languages (newest first among equals).

## API

| Route | Behaviour |
|---|---|
| `POST /v1/parse?model=<use_case>[:<version>]` | Body: `text`, `reference_time`, `timezone`, `options`. No `model_version` and no `language`: the language is always detected (503 without a detector). 422 when `model` is missing or malformed; 404 unknown use case or version; 503 when the use case has no servable model. |
| `GET /v1/models` | `{"models": [{"model": "<use_case>:<version>", "use_case", "version", "active", "loaded"}]}` — flat, one entry per servable model; per use case the active one first, then newest first |
| `POST /v1/training` | After training, the use case is rescanned in the running store; if its active version came from step 3 it moves to the new best version. Other use cases are untouched. No restart needed. |

`metadata` in the parse response now includes `use_case` next to `model_version`.

## Readiness

`inference` is ok when at least one use case is served. A use case whose active version
fails to load is reported as `inference:<use_case>` (not ok). A use case with no trained
model yet has no entry in `/v1/models` and does not make the service not-ready.

## Settings

- Removed: `MODEL_VERSION` (single global pin) → replaced by `MODEL_VERSIONS`.
- Added: `MAX_LOADED_VERSIONS`.
- `USE_CASE_PATH` is now only the default for the offline CLIs; the server ignores it.

## Concurrency

Routes are sync and run in a thread pool. Store reads/writes and lazy loads are
serialized by one lock, so two requests for the same unloaded version load it once.
