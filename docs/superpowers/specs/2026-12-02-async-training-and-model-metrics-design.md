# Use-case catalog, asynchronous training and model metrics — design

Date: 2026-12-02
Status: accepted
Builds on: `2026-12-02-multi-use-case-inference-design.md` (model references `<use_case>:<version>`)

## Goals

1. Clients can list the use cases that can be trained.
2. `POST /v1/training` returns immediately with the model reference; training runs in the
   background and its progress is polled.
3. Every model version has metrics from an end-to-end evaluation, readable over HTTP.

## Endpoints

| Route                                          | Behaviour                                                                                                                                                                                                                                                                       |
| ---------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `GET /v1/use-cases`                            | Registered use cases: `name`, `ontology_version`, `languages`, per-language `datasets` (`train`/`eval` present), `trainable_languages` (both present), and `models` (servable references). Folders that fail to load are listed with `valid: false` and `error`.                |
| `POST /v1/training`                            | Validates synchronously (404 unknown use case or dataset, 422 invalid ontology, datasets, language or version, 409 version bound to other inputs), then answers `202` with `{"accepted": true, "model": "<use_case>:<version>", "status", "reused", "status_url"}`.             |
| `GET /v1/training/{model}`                     | Job status for a `<use_case>:<version>` reference. 404 when neither a job nor a trained version exists.                                                                                                                                                                         |
| `GET /v1/metrics?model=<use_case>[:<version>]` | `{"model", "evaluation", "evaluated_at", "training"}` for a servable reference (bare name or `latest` = active version). `evaluation` is the end-to-end report, `null` until it exists; `training` holds the per-language classifier and slot metrics written at training time. |

## Training job lifecycle

`queued → training → succeeded`, or `failed` from `queued`/`training`. Evaluation is a
separate asynchronous step of each trained version: `evaluation.status` goes
`pending → running → succeeded | failed` (`skipped` when training failed).

- **Reuse:** if the training inputs' fingerprint matches an existing version, or a job
  already queued or running, no job is created. The response returns that model with
  `reused: true` and its current status.
- **Version id:** chosen at submit time (requested or generated), so the reference returned
  by `POST` is the job id.
- **Execution:** one background worker per process; the existing file lock still serializes
  training across processes (API and CLI).
- **Serving:** once training succeeds the trained use case is rescanned in the running model
  store, before evaluation, so the model serves while it is being evaluated.
- **Evaluation:** triggered once training succeeds and the model is served, on its own
  background worker, so training never queues behind an evaluation. It runs for each trained
  language that has an `eval.yaml`, with calibration, and is written to
  `<version>/evaluation.json`. Evaluation failure (e.g. Duckling down) does not fail the job:
  it stays `succeeded` with `evaluation.status: "failed"` and `error`.
- **Persistence:** job records are JSON files at `ARTIFACTS_DIR/.jobs/<use_case>/<version>.json`
  (atomic writes), so status survives restarts and is visible to every process. On startup,
  jobs left `queued` or `training` by a dead process are marked `failed` (`interrupted`);
  trained versions whose evaluation was `pending` or `running` (or legacy `evaluating` jobs)
  stay `succeeded` and their evaluation is queued again.
- **Versions without a job file** (trained before this change or by the CLI) report
  `succeeded`.

## Job record

```json
{
  "model": "reservation_management:20261202T150102123456Z",
  "use_case": "reservation_management",
  "version": "20261202T150102123456Z",
  "status": "succeeded",
  "languages": ["en", "fr"],
  "training_fingerprint": "<sha256>",
  "submitted_at": "...",
  "started_at": "...",
  "finished_at": "...",
  "error": null,
  "evaluation": {
    "status": "running",
    "error": null,
    "started_at": "...",
    "finished_at": null
  }
}
```

`evaluation.status` is one of `pending`, `running`, `succeeded`, `failed`, `skipped`.
