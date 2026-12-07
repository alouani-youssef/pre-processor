# Pre-Processor

A reusable, trainable **NLU engine** that turns a free-text message into structured, typed, validated data: the message's **language**, its **intent**, the **entities** it contains, and the **slots** those entities fill for a use case.

Each use case is a YAML ontology plus annotated datasets, trained into versioned models; one server serves every registered use case at once. The engine is **extractive**: every value it returns is copied from the message or picked from a fixed list. It does **not** use LLMs, generate text, or manage conversations.

> **Status:** all eight build phases are implemented (language, entities, intents, slots, evaluation, packaging, registry, inference API, asynchronous training). Two use cases are registered: `reservation_management` (EN/FR) and `complaint_management` (EN). Open work is in [`ROADMAP.md`](ROADMAP.md).

---

## Example

Real output of `reservation_management:v1.0.0` (entity `metadata` and some empty slots trimmed):

```bash
curl -s 'localhost:3000/v1/parse?model=reservation_management:v1.0.0' \
  -H 'content-type: application/json' \
  -d '{"text": "Book a table for 3 people tomorrow at 8 PM, name John Smith",
       "reference_time": "2026-12-02T08:00:00Z", "timezone": "Africa/Casablanca"}'
```

```json
{
  "text": "Book a table for 3 people tomorrow at 8 PM, name John Smith",
  "language": { "code": "en", "confidence": 1.0 },
  "intent": { "name": "reservation.create", "confidence": 0.887 },
  "intents": [
    { "name": "reservation.create", "confidence": 0.887 },
    { "name": "reservation.availability", "confidence": 0.059 },
    { "name": "none", "confidence": 0.013 }
  ],
  "entities": [
    {
      "type": "number",
      "raw": "3",
      "value": 3,
      "start": 17,
      "end": 18,
      "extractor": "duckling",
      "confidence": null,
      "role": null
    },
    {
      "type": "date",
      "raw": "tomorrow at 8 PM",
      "value": "2026-12-03",
      "start": 26,
      "end": 42,
      "extractor": "duckling",
      "confidence": null,
      "role": null
    },
    {
      "type": "time",
      "raw": "tomorrow at 8 PM",
      "value": "20:00",
      "start": 26,
      "end": 42,
      "extractor": "duckling",
      "confidence": null,
      "role": null
    }
  ],
  "slots": {
    "party_size": {
      "value": 3,
      "type": "number",
      "required": true,
      "status": "filled",
      "source": "entity",
      "confidence": 0.999,
      "reason": null,
      "rejected": []
    },
    "booking_date": {
      "value": "2026-12-03",
      "type": "date",
      "required": true,
      "status": "filled",
      "source": "entity",
      "confidence": 0.999,
      "reason": null,
      "rejected": []
    },
    "booking_time": {
      "value": "20:00",
      "type": "time",
      "required": true,
      "status": "filled",
      "source": "entity",
      "confidence": 0.992,
      "reason": null,
      "rejected": []
    },
    "customer_name": {
      "value": "John Smith",
      "type": "person",
      "required": true,
      "status": "filled",
      "source": "entity",
      "confidence": 0.999,
      "reason": null,
      "rejected": []
    },
    "phone": {
      "value": null,
      "type": "phone",
      "required": false,
      "status": "empty",
      "source": null,
      "confidence": null,
      "reason": "not mentioned",
      "rejected": []
    }
  },
  "labels": [],
  "missing_slots": [],
  "metadata": {
    "model": "reservation_management:v1.0.0",
    "use_case": "reservation_management",
    "model_version": "v1.0.0",
    "processing_time_ms": 16.11
  }
}
```

"tomorrow" is resolved against the request's `reference_time` and `timezone`, never the server clock. Offsets are zero-based Unicode code points with an exclusive `end`, in the original text.

## How it works

```text
text ─► 0 Language ─► 1 Entity recognition ─► 2 Normalization ─► 3 Intent ─► 4 Slot tagging ─► 5 Slot resolution ─► response
        FastText       patterns · status dict   typed values        TF-IDF +     spaCy spancat     value · constraints ·
        normalize      Duckling (2nd pass)      constraint flags    LogReg       (trained)         threshold · state
        spaCy tokens   overlap resolution                           (trained)
```

| Layer         | Implementation                                                                                                                                                                                                                                              | Trained?   |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- |
| 0. Language   | FastText `lid.176.ftz` with digit/email masking and relative EN/FR confidence; normalization with an offset map; spaCy tokenizer                                                                                                                            | pretrained |
| 1–2. Entities | regex patterns (`reference`, `email`, `phone`, `rating`), a RapidFuzz status dictionary, then Duckling (`number`, `date`, `time`) on the text with pattern spans blanked; precedence-based overlap resolution; per-type normalization and constraint checks | no         |
| 3. Intent     | TF-IDF (word 1–2 + char 2–5 n-grams) + Logistic Regression per language, a built-in `none` class and a threshold; label classifiers                                                                                                                         | yes        |
| 4. Slots      | spaCy `spancat_singlelabel` per language over 1–16-token spans, with entity placeholders as features                                                                                                                                                        | yes        |
| 5. Resolution | best candidate passing the entity constraints and the slot threshold; states `filled`, `needs_confirmation`, `invalid`, `ambiguous`, `missing`, `empty`                                                                                                     | no         |

Details, including the runtime, the model store and the training lifecycle: [`ARCHITECTURE.md`](ARCHITECTURE.md).

## Quickstart

### With Docker (recommended)

```bash
cp .env.example .env
docker compose up --build
curl localhost:3000/health   # {"status":"ok"}
curl localhost:3000/ready    # 200 when Postgres, Duckling and the models are OK, 503 otherwise
open http://localhost:3000/docs   # Swagger UI
```

This starts `app` (FastAPI on port 3000, `src/` mounted with auto-reload), `postgres` (17) and `duckling` (`rasa/duckling:0.2.0.2-r4`). The image bundles the spaCy models and the FastText model.

### Locally with uv

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12 (pinned `>=3.12,<3.13`: FastText has no build for newer Pythons).

```bash
uv sync    # also installs en_core_web_md and fr_core_news_md 3.8.0
mkdir -p models && curl -fsSL -o models/lid.176.ftz \
  https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz
docker compose up -d postgres duckling
DATABASE_HOST=localhost uv run alembic upgrade head
DATABASE_HOST=localhost DUCKLING_URL=http://localhost:8000 uv run start
```

Document use cases use a sentence encoder per language (`ENCODERS`, default `en` → `BAAI/bge-small-en-v1.5`, `fr` → `intfloat/multilingual-e5-small`; each about 130 MB, pinned by revision). Download them once; training and inference never reach the network:

```bash
uv run python -m app.classification.encoder download   # → models/encoders/bge-small-en-v1.5/
uv run python -m app.classification.encoder download \
  --model-id intfloat/multilingual-e5-small --to models/encoders/multilingual-e5-small
```

`.env` points at the Docker service names (`postgres`, `duckling`); on the host, override them with `localhost` as shown. The FastText model is pinned by SHA-256 in the `Dockerfile`; `models/`, `artifacts/` and `packages/` are git-ignored.

> **Apple Silicon:** `fasttext-numpy2-wheel` has no prebuilt macOS arm64 wheel, so `uv sync` compiles it. Install the Xcode Command Line Tools first (`xcode-select --install`).

### Train and query a model

```bash
curl -s localhost:3000/v1/use-cases                                   # what can be trained
curl -s -X POST localhost:3000/v1/training -H 'content-type: application/json' \
  -d '{"use_case": "reservation_management", "language": "all"}'      # 202 + model reference
curl -s localhost:3000/v1/training/reservation_management:<version>   # poll status + evaluation
curl -s 'localhost:3000/v1/metrics?model=reservation_management:<version>'
curl -s 'localhost:3000/v1/parse?model=reservation_management' ...    # bare name = active version
```

## Studio UI

A read-only web UI (Data, Config and Models views) is served at `/ui`; `GET /` redirects there.

- **Production** (Docker image, which builds `ui/` into `ui/dist`): `http://localhost:3000/ui/`.
- **Development:** `uv run start` (API on port 3000), then `cd ui && npm install && npm run dev` and open `http://localhost:5173/ui/`. The Vite dev server proxies `/v1`, `/health` and `/ready` to `localhost:3000`.
- Locally without Docker, run `cd ui && npm run build` once so the API serves `ui/dist` (setting `UI_DIST_DIR`, default `ui/dist`). Without a build, `/ui` is not mounted.

The Studio fills the window: a top bar (use-case switcher, Data · Config · Models tabs, language and split toggles on the Data view, the active model), then resizable side panels. Drag a panel edge, or focus it and use ←/→, to resize it; the arrow button collapses it. Sizes are remembered per view.

**Data view.** Utterances are paged, searched and filtered **on the server**. Page sizes are 25, 50, 100 and 200. The sidebar's intent and entity counts, and the counts in the dropdowns, show what clicking that value would return given the other filters. Issue totals and file-level issues always cover the whole file. The state lives in the URL, so a link reproduces the view:

| Param | Meaning |
|---|---|
| `lang`, `split` | language and `train` / `eval` |
| `q` | text or id contains (case-insensitive); matches are highlighted |
| `intent`, `entity`, `role`, `label` | exact values; combined with AND |
| `issues` | `any`, `error` or `warning` |
| `page`, `size` | page number (a page past the end shows the last page) and page size |

Keyboard: `/` focuses the search; `[` and `]` go to the previous and next page (ignored while typing).

**Bundle check.** The views load lazily, and Recharts only with Models. After `npm run build`, `node scripts/check-bundle.mjs` (from `ui/`) fails if the entry chunk contains Recharts or exceeds 400 KB.

## API

Interactive docs at `/docs` (Swagger UI) and `/openapi.json`, grouped by tag: `health`, `language`, `inference`, `models`, `training`, `evaluation`. Errors raised by the API are `{"detail": "<message>"}`; validation errors are FastAPI's `422` body.

### Model references

Every endpoint that takes a model uses the Docker-style reference **`<use_case>[:<version>]`**: the model name is the use case name. A bare name means `<use_case>:latest`, and `latest` resolves to the use case's **active version**: the `MODEL_VERSIONS` pin → the active registry deployment → the newest package → the artifact version covering the most languages, newest first. `latest` is reserved and cannot be a trained version. Malformed references (`:v1`, `name:`, `a:b:c`) are `422`.

### Endpoints

| Endpoint                              | Tag        | Purpose                                                                                                                                             | Status codes       |
| ------------------------------------- | ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------ |
| `GET /health`                         | health     | Liveness: the process is up                                                                                                                         | 200                |
| `GET /ready`                          | health     | Postgres + Duckling (live, 3 s deadline) and model loading per language and use case                                                                | 200, 503           |
| `POST /v1/detect`                     | language   | `status` (`detected` / `unsupported` / `uncertain`), `language`, `confidence`, FastText `candidates`                                                | 200, 422, 503      |
| `POST /v1/normalize`                  | language   | `original`, `text`, `lowered`, `spans` (normalized char → original range)                                                                           | 200, 422           |
| `POST /v1/tokenize`                   | language   | `detection` + `tokens` (original and normalized offsets, word features); `tokens: null` unless detected                                             | 200, 422, 503      |
| `POST /v1/process`                    | language   | `detection`, `normalized` and `tokens` in one call                                                                                                  | 200, 422, 503      |
| `GET /v1/languages`                   | language   | Supported languages and their capabilities                                                                                                          | 200                |
| `POST /v1/parse?model=`               | inference  | Full pipeline (layers 0–5) for one model                                                                                                            | 200, 404, 422, 503 |
| `GET /v1/models`                      | models     | Every servable model: `model`, `use_case`, `version`, `active`, `loaded`; active first, then newest                                                 | 200, 503           |
| `GET /v1/metrics?model=`              | models     | `{model, evaluation, evaluated_at, training}` of a version                                                                                          | 200, 404, 422, 503 |
| `GET /v1/use-cases`                   | training   | Registered use cases: `ontology_version`, `languages`, `datasets`, `trainable_languages`, `models`; invalid folders with `valid: false` and `error` | 200                |
| `GET /v1/use-cases/{name}`            | studio     | Ontology, revision and dataset availability of one use case                                                                                         | 200, 404           |
| `GET /v1/use-cases/{name}/datasets/{lang}/{split}` | studio | One page of a dataset: `offset`, `limit` (1–200, default 50), filters `q`, `intent`, `entity`, `role`, `label`, `issues`; returns `examples` (each with its `issues`), `total`, `total_all`, `facets`, `issue_totals`, `file_issues`, `revision` | 200, 404, 422      |
| `GET /v1/use-cases/{name}/versions`   | studio     | Versions of a use case from job records and artifacts, newest first                                                                                 | 200, 404           |
| `GET /v1/models/{model}/training`     | studio     | Training record (`training.json`) of a version                                                                                                      | 200, 404, 422      |
| `POST /v1/training`                   | training   | Queue training; `202` with the model reference                                                                                                      | 202, 404, 409, 422 |
| `GET /v1/training/{model}`            | training   | Job status of `<use_case>:<version>`                                                                                                                | 200, 404, 422      |
| `POST /v1/evaluate?model=&calibrate=` | evaluation | Run the end-to-end evaluation of a version now (synchronous)                                                                                        | 200, 404, 422      |

The `/v1` language endpoints take `{"text": "..."}` (1–10,000 characters).

### `POST /v1/parse`

Body: `text` (1–10,000 characters, not blank), `reference_time` (ISO 8601 **with** offset), `timezone` (IANA name), and optional `options` (`include_entities`, `include_slots`, `include_intents`, all `true` by default). The request never names a language: it is always detected. `unsupported` / `uncertain` languages, or a language the version was not trained for, return `200` with an empty result.

| Code | When                                                                                                  |
| ---- | ----------------------------------------------------------------------------------------------------- |
| 404  | unknown use case or version                                                                           |
| 422  | invalid body or malformed reference                                                                   |
| 503  | the use case has no servable model, the model failed to load, or the language detector is unavailable |

### Training

`POST /v1/training` body: `use_case` (a name from `/v1/use-cases`), `language` (`all` default, `en`, `fr`), optional `version` (`[A-Za-z0-9][A-Za-z0-9._+-]{0,99}`, not `latest`; generated as a UTC timestamp such as `20261202T134501123456Z` when omitted). It is validated synchronously and answers:

```json
{
  "accepted": true,
  "model": "reservation_management:20261202T134501123456Z",
  "status": "queued",
  "reused": false,
  "status_url": "/v1/training/reservation_management:20261202T134501123456Z"
}
```

- **Reuse:** the inputs are fingerprinted (SHA-256 of `def.yaml` and the selected `train.yaml` files). If a trained version or a queued/running job has the same fingerprint, no job is created and that model is returned with `reused: true`, even if another version was requested. Eval data never creates a version.
- **Document use cases** (a `def.yaml` with `segments:`) train their document labels here: one calibrated classifier per label on pooled encoder embeddings, abstaining below `precision_target` (default 0.90). Span entities and their normalized objects come in later steps; until then entity slots are returned `empty` with a reason.
- **Errors:** `404` unknown use case or missing dataset · `422` invalid ontology, dataset, language or version · `409` the version is already bound to different inputs.
- **Lifecycle** (`GET /v1/training/{model}`): `status` goes `queued` → `training` → `succeeded` (or `failed` with `error`). As soon as training succeeds the model is **served** (no restart) and its **evaluation is triggered asynchronously** on a separate worker, so the next training never waits for it. `evaluation.status` goes `pending` → `running` → `succeeded` / `failed`, with `started_at`, `finished_at` and `error`. A failed evaluation (e.g. Duckling down) does not fail the job.
- **Persistence:** job records live in `artifacts/.jobs/<use_case>/<version>.json` and survive restarts. At startup, interrupted training is marked `failed` (`interrupted`) and unfinished evaluations are queued again.

```json
{
  "model": "reservation_management:20261202T134501123456Z",
  "use_case": "reservation_management",
  "version": "20261202T134501123456Z",
  "status": "succeeded",
  "languages": ["en", "fr"],
  "training_fingerprint": "9c1e…",
  "submitted_at": "2026-12-02T13:45:01Z",
  "started_at": "2026-12-02T13:45:01Z",
  "finished_at": "2026-12-02T13:49:40Z",
  "error": null,
  "evaluation": {
    "status": "running",
    "error": null,
    "started_at": "2026-12-02T13:49:41Z",
    "finished_at": null
  }
}
```

### Metrics and evaluation

- `GET /v1/metrics?model=<use_case>[:<version>]` returns the resolved `model`, the end-to-end `evaluation` report (`null` until evaluated), `evaluated_at`, and `training`: the per-language metrics written at training time (`{"classifiers": {lang: …}, "slots": {lang: …}}`).
- `POST /v1/evaluate?model=<use_case>[:<version>]&calibrate=true` evaluates a version on each language's `eval.yaml` and returns the report directly (it does not write `evaluation.json`). `latest` resolves to the served active version, then the `MODEL_VERSIONS` pin, then the newest complete artifact version. `404`: unknown use case, missing eval dataset, or no such trained version.

The report has, per language: `intent` and `intent_base` (base sentences only) accuracy / macro F1 / per-intent precision-recall, `labels`, `slots_span` (exact span match), `slots_value` (normalized value match) and, with `calibrate`, threshold sweeps; at the top, `recommended_thresholds`.

## Command-line tools

| Command                                                                                             | Purpose                                                                                                                                                               |
| --------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `uv run start`                                                                                      | Run the API (`app.app:main`, Uvicorn on `HOST:PORT`)                                                                                                                  |
| `uv run python -m app.datasets validate\|report\|register`                                          | Validate datasets against the ontology (errors exit 1) · per-intent / per-slot counts, duplicates, train/eval overlap · record dataset versions + SHA-256 in Postgres |
| `uv run python -m app.classification --version <v>`                                                 | Train intent + label classifiers into `artifacts/<use_case>/<v>/classifiers/`                                                                                         |
| `uv run python -m app.slots --version <v>`                                                          | Train the slot tagger into `artifacts/<use_case>/<v>/slots/` (needs Duckling)                                                                                         |
| `uv run evaluation --version <v> [--no-calibrate] [--output f.json]`                                | End-to-end evaluation report (needs Duckling)                                                                                                                         |
| `uv run python -m app.evaluation.entities [--split all]`                                            | Layer 1–2 scorecard: recall per entity type (needs Duckling)                                                                                                          |
| `uv run python -m app.packaging build --version <v>` · `verify <dir>`                               | Build an immutable package in `packages/<use_case>/<v>/` · re-check its checksums                                                                                     |
| `uv run python -m app.registry register <dir>` · `publish <uc> <v>` · `rollback <uc>` · `list <uc>` | Model registry in Postgres; the published version becomes `latest`                                                                                                    |

The CLIs default to `USE_CASE_PATH` (`--use-case` to change) and accept `--language en|fr|all`. Pass the same `--version` to both training CLIs so they share one version directory; the API does both in one job. On the host, set `DUCKLING_URL=http://localhost:8000` (or `--duckling-url`) and `DATABASE_HOST=localhost`.

## Configuration

Settings are read from environment variables, then `.env` (`src/settings/envs.py`).

| Variable                                  | Default                                             | Purpose                                                                       |
| ----------------------------------------- | --------------------------------------------------- | ----------------------------------------------------------------------------- |
| `HOST` / `PORT`                           | `0.0.0.0` / `3000`                                  | API bind address and port                                                     |
| `DATABASE_HOST`                           | `localhost`                                         | Postgres host (`postgres` inside compose)                                     |
| `DATABASE_PORT`                           | `5432`                                              | Postgres port                                                                 |
| `DATABASE_USERNAME` / `DATABASE_PASSWORD` | `postgres` / `postgres`                             | Credentials (special characters are escaped)                                  |
| `DATABASE_DB`                             | `app_db`                                            | Database name                                                                 |
| `DUCKLING_URL`                            | `http://localhost:8000`                             | Duckling base URL (`http://duckling:8000` inside compose)                     |
| `DUCKLING_TIMEOUT_SECONDS`                | `5`                                                 | HTTP timeout per Duckling call                                                |
| `DUCKLING_PORT`                           | `8000`                                              | Host port compose publishes Duckling on                                       |
| `USE_CASES_DIR`                           | `uses_cases`                                        | Use-case registry; every valid folder is served                               |
| `USE_CASE_PATH`                           | `uses_cases/reservation_management/def.yaml`        | Default ontology for the CLIs                                                 |
| `ARTIFACTS_DIR`                           | `artifacts`                                         | Trained versions, job records, training lock                                  |
| `PACKAGES_DIR`                            | `packages`                                          | Immutable model packages                                                      |
| `MODEL_VERSIONS`                          | `{}`                                                | Per-use-case version pins (JSON), e.g. `{"reservation_management": "v1.0.0"}` |
| `MAX_LOADED_VERSIONS`                     | `4`                                                 | Non-active versions kept in memory (LRU)                                      |
| `FASTTEXT_MODEL_PATH`                     | `models/lid.176.ftz`                                | FastText language identification model                                        |
| `SPACY_MODELS`                            | `{"en": "en_core_web_md", "fr": "fr_core_news_md"}` | spaCy package per language (JSON)                                             |
| `ENCODERS`                                | `{"en": "models/encoders/bge-small-en-v1.5", "fr": "models/encoders/multilingual-e5-small"}` | sentence-encoder folder per language, document use cases (JSON) |
| `LANGUAGE_THRESHOLD`                      | `0.80`                                              | Minimum relative EN/FR confidence for `detected`                              |
| `LANGUAGE_FLOOR`                          | `0.30`                                              | Minimum raw FastText score of the top language                                |

## Use cases & datasets

A **use case** is a folder `uses_cases/<name>/` whose `def.yaml` declares `name: <name>` (folders that disagree are not served and are reported by `/ready`):

```text
uses_cases/reservation_management/
  def.yaml           intents, entities (typed, with constraints), labels, slots per intent, thresholds
  en/train.yaml      annotated training set
  en/eval.yaml       annotated evaluation set
  fr/…
  dictionaries/      optional files referenced by def.yaml (document use cases: dictionaries, keyword rules)
```

A use case is either a **message** use case (short utterances: intent, entities, slots) or a **document** use case (long texts such as job postings), which `def.yaml` declares with a `segments:` section. Everything specific to a use case lives in its folder; the engine code under `src/app` names no use case.

| Use case                      | Languages  | Intents                                                                                                                                                                      | Highlights                                                                                                  |
| ----------------------------- | ---------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| `reservation_management` (v4) | `en`, `fr` | `reservation.create`, `.check_in`, `.modify`, `.cancel`, `.status`, `.availability`, `policy.inquiry`, `policy.cancellation`, `feedback.submit`, `feedback.inquiry` + `none` | role slots (`previous_value` / `new_value`), labels `policy_topic`, `feedback_rating`, `modification_field` |
| `complaint_management` (v1)   | `en`       | `complaint.submit` + `none`                                                                                                                                                  | free-text slots (`happened_at`, `location`, `feedback`…), `complaint_type` status dictionary                |
| `job_description` (v1)        | `en`       | `job.posting` + `none`                                                                                                                                                       | document use case: 7 document labels (`role_kind`, `seniority`, `sponsorship`, …) and 7 span entities. Trainable through `POST /v1/training` (labels; entities in later steps); dataset built by the owner's export scripts (`scripts/README.md`) |

Datasets declare a fixed `reference_time` and timezone, so expected values for relative dates stay correct over time. Annotated values come in three kinds:

| Kind             | Example                                                      | Offsets                                        |
| ---------------- | ------------------------------------------------------------ | ---------------------------------------------- |
| Span             | `customer_name: "John Smith"`, `feedback_text` (exact quote) | `start`/`end`, with `text[start:end] == value` |
| Span with a role | `previous_value: "3"` / `new_value: "5"` in a modification   | yes                                            |
| Label            | `policy_topic: dress_code`                                   | no                                             |

How to annotate: [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md). To add a use case: create the folder and `def.yaml`, add `<lang>/train.yaml` and `eval.yaml`, run `python -m app.datasets validate --use-case uses_cases/<name>/def.yaml`, then `POST /v1/training`.

## Project layout

```text
src/app/          the application (layers, API, training, inference): see ARCHITECTURE.md §8
src/settings/     pydantic-settings configuration
ui/               Studio UI (Vite + React), built into ui/dist and served at /ui
uses_cases/       registered use cases: def.yaml + <lang>/{train,eval}.yaml (+ dictionaries/)
migrations/       Alembic: baseline, dataset versions, model registry
tests/unit/       fast tests, run by default
tests/integration/  need docker compose services (marker `integration`)
docs/             annotation guidelines, data notes, design specs and plans
```

## Development

```bash
uv run pytest                     # unit tests (integration tests deselected)
docker compose up -d postgres duckling
DATABASE_HOST=localhost DUCKLING_URL=http://localhost:8000 uv run pytest -m integration
uv run ruff check src tests       # lint (line length 100)
uv run mypy src                   # type-check (strict)
uv run alembic revision -m "..."  # new migration
DATABASE_HOST=localhost uv run alembic upgrade head
```

## Docs

- [`ARCHITECTURE.md`](ARCHITECTURE.md): the layers, runtime, model store, training lifecycle and storage
- [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md): requirements, contracts and the HTTP reference
- [`ROADMAP.md`](ROADMAP.md): build history, data targets, open decisions
- [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md): how to annotate datasets
- [`docs/superpowers/specs/`](docs/superpowers/specs/) and [`plans/`](docs/superpowers/plans/): per-feature designs and plans
