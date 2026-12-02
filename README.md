# Pre-Processor

A reusable, trainable **NLU engine** that turns a free-text message into structured, typed, validated data: the message's **language**, its **intent**, the **entities** it contains, and the **slots** those entities fill for the active use case.

You configure and train it for one use case at a time. The first one is restaurant reservation messages in English and French. The engine is **extractive**: every value it returns is copied from the message or picked from a fixed list. It does **not** use LLMs, generate text, or manage conversations (see [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md) §1.3).

> **Status:** Phase 1 (Foundation) is complete. Language processing, extraction and classification are **not implemented yet**. See [Roadmap](#roadmap).

---

## Example

**Target output (not implemented yet).** This is the public contract the engine is being built towards. The contract types already exist in `app.core.contracts`.

```text
EN: "Book a table for 3 people tomorrow at 8 PM"
FR: "Je voudrais réserver une table pour 4 personnes demain à 20h"
```

```json
{
  "text": "Book a table for 3 people tomorrow at 8 PM",
  "language": { "code": "en", "confidence": 0.99 },
  "intent": { "name": "reservation.create", "confidence": 0.96 },
  "intents": [{ "name": "reservation.create", "confidence": 0.96 }],
  "entities": [
    {
      "type": "party_size",
      "raw": "3",
      "value": 3,
      "start": 17,
      "end": 18,
      "extractor": "duckling",
      "confidence": null,
      "role": null,
      "metadata": {}
    }
  ],
  "slots": {
    "party_size": {
      "value": 3,
      "type": "number",
      "required": true,
      "status": "filled",
      "source": "entity"
    },
    "booking_date": {
      "value": "2026-12-01",
      "type": "date",
      "required": true,
      "status": "filled",
      "source": "entity"
    },
    "booking_time": {
      "value": "20:00",
      "type": "time",
      "required": true,
      "status": "filled",
      "source": "entity"
    },
    "customer_name": {
      "value": null,
      "type": "person",
      "required": true,
      "status": "missing",
      "source": null
    }
  },
  "labels": [],
  "missing_slots": ["customer_name"],
  "metadata": { "model_version": "1.0.0", "processing_time_ms": 18 }
}
```

Relative dates such as "tomorrow" are always resolved against the request's explicit `reference_time` and `timezone`. The engine never reads the server clock.

## How it works

```text
text ─► Language Server ─► ┬─► Intent Engine ──────────────┐
        (detect, normalize, │   (TF-IDF + LogReg, ranking)  │
         tokenize, offsets) └─► Entity Engine ──────────────┤
                                (Duckling, dictionaries,    ├─► Slot Engine ─► structured response
                                 patterns, spaCy NER)       │   (mapping, validation)
                                                            ┘
```

The design keeps three concerns apart, each with its own contracts and tests:

1. **Language intelligence:** the structure of the text (language detection with FastText, normalization, tokenization with spaCy).
2. **Domain intelligence:** the use case's intents, entities, labels and slots, declared in YAML.
3. **Training intelligence:** datasets, training, evaluation, versioned model packages.

The full architecture is in [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md).

## Roadmap

Full roadmap with deliverables and open decisions: [`ROADMAP.md`](ROADMAP.md). The MVP is done when the checklist in `TECHNICAL_SPECS.md` §16 passes end to end.

- [x] **Phase 1: Foundation.** Python 3.12 toolchain, settings, typed contracts, use-case ontology + loader, Postgres + Alembic, `/health` and `/ready`, test conventions.
- [x] **Phase 2: Language Server.** FastText detection, normalization with offset mapping, spaCy tokenization, capability registry, `/v1` endpoints.
- [ ] **Phase 3: Entity extraction.** Duckling adapter, dictionary and pattern extractors, aggregation and overlap resolution.
- [ ] **Phase 4: Dataset and annotation management.** Dataset loading, validation, versioning, splits.
- [ ] **Phase 5: Intent classification.** TF-IDF + Logistic Regression, ranking, unknown-intent threshold.
- [ ] **Phase 6: Slot engine.** Entity-to-slot mapping, roles, required and ambiguous slots, validation.
- [ ] **Phase 7: Evaluation and packaging.** Metrics, threshold calibration, immutable model packages, registry.
- [ ] **Phase 8: Inference API.** Unified prediction endpoint wiring all engines.

## Quickstart

### With Docker (recommended)

```bash
cp .env.example .env
docker compose up --build
curl localhost:3000/health   # {"status":"ok"}
curl localhost:3000/ready    # 200 when Postgres, Duckling and the language models are OK, 503 otherwise
```

This starts three services: `app` (FastAPI on port 3000, with `src/` mounted and auto-reload), `postgres` (17) and `duckling` (`rasa/duckling:0.2.0.2-r4`).

### Locally with uv

Requires [uv](https://docs.astral.sh/uv/) and Python 3.12.

```bash
uv sync    # also installs the spaCy models en_core_web_md and fr_core_news_md
mkdir -p models && curl -fsSL -o models/lid.176.ftz \
  https://dl.fbaipublicfiles.com/fasttext/supervised-models/lid.176.ftz
docker compose up -d postgres duckling
DATABASE_HOST=localhost DUCKLING_URL=http://localhost:8000 uv run start
```

`.env` points at the Docker service names (`postgres`, `duckling`). When you run on the host, override them with `localhost` as shown above.

The language models are pinned: the spaCy models in `uv.lock` (version 3.8.0), and FastText `lid.176.ftz` by its SHA-256 in the `Dockerfile`. The Docker image includes all three. `models/` is git-ignored.

> **Apple Silicon:** `fasttext-numpy2-wheel` has no prebuilt macOS arm64 wheel, so `uv sync` compiles it from source. You need the Xcode Command Line Tools (`xcode-select --install`). The Docker image is unaffected.

## API

Layer 0 (language) is served under `/v1`. Every `POST` takes `{"text": "..."}` (1 to 10,000 characters). Interactive docs: `localhost:3000/docs`.

| Endpoint             | Returns                                                                                                      |
| -------------------- | ------------------------------------------------------------------------------------------------------------ |
| `GET /health`        | `{"status": "ok"}` when the process is up                                                                    |
| `GET /ready`         | Postgres, Duckling, FastText and spaCy status; 503 if any failed                                             |
| `POST /v1/detect`    | `status` (`detected` / `unsupported` / `uncertain`), `language`, `confidence`, FastText `candidates`         |
| `POST /v1/normalize` | `original`, normalized `text`, `lowered`, and `spans` mapping each normalized character back to the original |
| `POST /v1/tokenize`  | `detection` plus `tokens` (original and normalized offsets, word features)                                   |
| `POST /v1/process`   | `detection`, `normalized` and `tokens` in one call                                                           |
| `GET /v1/languages`  | supported languages and their capabilities                                                                   |

Inference (all layers) is served per use case and model version:

| Endpoint                                  | Returns                                                                                   |
| ----------------------------------------- | ----------------------------------------------------------------------------------------- |
| `POST /v1/parse?model=<use_case>[:<version>]` | intent, entities, slots, labels; `metadata.use_case` and `metadata.model_version` say which model answered |
| `GET /v1/models`                          | flat list of models: `model` (`<use_case>:<version>`), `use_case`, `version`, `active`, `loaded`; active first per use case |
| `GET /v1/use-cases`                       | use cases available for training: datasets per language, `trainable_languages`, `models` |
| `POST /v1/training`                       | queues training, answers `202` with `{"accepted": true, "model": "<use_case>:<version>"}` |
| `GET /v1/training/{model}`                | job status: `queued` / `training` / `succeeded` / `failed`, plus the async `evaluation` status |
| `GET /v1/models/metrics?model=<use_case>[:<version>]`| end-to-end evaluation report and training metrics of a model version |
| `POST /v1/evaluate?model=<use_case>[:<version>]` | runs the end-to-end evaluation of a model version now (`&calibrate=false` to skip calibration) |

Every use case under `USE_CASES_DIR` is served at once. Its folder name must equal the `name:` in its `def.yaml`; that name is the model name in `/v1/parse?model=<use_case>[:<version>]` (like a Docker image tag) and the `use_case` field in training and evaluation requests. References are normalized Docker-style: a bare name means `<use_case>:latest`, and `latest` (a reserved tag that training refuses as a version) resolves to the active version. `model=reservation_management:v1.0.0` pins a version; `model=reservation_management` and `model=reservation_management:latest` use the active version (`MODEL_VERSIONS` pin, then the registry deployment, then the newest package or the artifact version covering the most languages). Only active versions load at startup; others load on first use. Unknown use case or version gives 404; a use case with no trained model gives 503. The response `metadata.model` gives the resolved reference (e.g. `reservation_management:v1.1.0`). The request never names a language: it is always detected, and the detected language is returned in `language`. A version trained for one language only answers that language; other detected languages get an empty result. See `docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md`.

```bash
curl -s 'localhost:3000/v1/parse?model=reservation_management:v1.0.0' -H 'content-type: application/json' \
  -d '{"text": "Book a table for 4 tomorrow at 8pm", "reference_time": "2026-12-02T08:00:00Z", "timezone": "Africa/Casablanca"}'
```

The engine detects the language itself and never guesses: `unsupported` and `uncertain` are 200 answers with `tokens: null`. A model that failed to load gives 503 on the endpoints that need it.

```bash
curl -s localhost:3000/v1/process -H 'content-type: application/json' \
  -d '{"text": "Je voudrais réserver une table pour 4 personnes"}'
```

### Dataset tooling

```bash
uv run python -m app.datasets validate                 # errors exit 1; run before training
uv run python -m app.datasets report --split train     # examples per intent, slot shortfalls
DATABASE_HOST=localhost uv run alembic upgrade head
DATABASE_HOST=localhost uv run python -m app.datasets register   # validate, then record versions
```

`register` records each file's version and SHA-256 in Postgres. Registering the same content again is a no-op; changed content needs a new `version` in the file header.

### Intent and label classifiers

```bash
uv run python -m app.classification --version local-1
uv run python -m app.slots --version local-1    # Duckling must be running
```

The API trains classifiers and slots together, asynchronously:

```bash
curl -s localhost:3000/v1/use-cases            # what can be trained, datasets per language, models
curl -s -X POST localhost:3000/v1/training -H 'content-type: application/json' \
  -d '{"use_case": "reservation_management", "language": "all"}'
```

`use_case` is a name from `GET /v1/use-cases`. `language` defaults to `all` and can be `en` or
`fr`; the optional `version` is generated as a timestamped version when omitted (`latest` is
reserved). The request is validated at once and answers `202`:

```json
{
  "accepted": true,
  "model": "reservation_management:20261202T134501123456Z",
  "status": "queued",
  "reused": false,
  "status_url": "/v1/training/reservation_management:20261202T134501123456Z"
}
```

Poll `GET /v1/training/<model>`: `status` goes `queued` → `training` → `succeeded` (or
`failed` with `error`). The model is served as soon as training ends, and its evaluation is then
triggered asynchronously on a separate worker, so the next training does not wait for it.
`evaluation.status` goes `pending` → `running` → `succeeded` (or `failed`), with `started_at` and
`finished_at`. Each trained language is evaluated on its `eval.yaml` (Duckling required), and
`GET /v1/models/metrics?model=<model>` returns that evaluation report plus the training-time
classifier and slot metrics (`<use_case>:latest` works too). An evaluation failure keeps the
model `succeeded` with `evaluation.status: "failed"`. Evaluations interrupted by a restart are
queued again at startup.

If the selected train splits and use-case definition have not changed, the API returns the
existing version (or the job already running for those inputs) with `reused: true` and does not
retrain, even if a different version was requested. Changes to eval data alone do not trigger
training. A supplied version already used for different training inputs returns `409`; invalid
data returns `422`; an unknown use case or missing dataset returns `404`. Job records are kept in
`artifacts/.jobs/` and survive restarts; jobs interrupted by a restart are marked `failed`.
See `docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md`.

Artifacts go to `artifacts/<use_case>/<model_version>/` (git-ignored):

```text
artifacts/reservation_management/<model_version>/
  classifiers/en/intent.joblib
  slots/en/model/
```

For local per-model training, pass the same `--version` to both CLIs so their outputs share that
directory. Packaging uses the same value with `python -m app.packaging build --version <version>`.
Training refuses datasets that fail validation; the classifier report includes a threshold sweep
for the `none` decision.

### Entity scorecard

Measures layers 1–2 against the annotated datasets. Duckling must be running:

```bash
docker compose up -d duckling
DUCKLING_URL=http://localhost:8000 uv run python -m app.evaluation.entities            # eval sets
DUCKLING_URL=http://localhost:8000 uv run python -m app.evaluation.entities --split all
```

`.env` points `DUCKLING_URL` at the Docker service name `duckling`, which only resolves inside Docker Compose. On your machine, override it as shown (or pass `--duckling-url`).

## Configuration

All settings are read from environment variables, then from `.env` (see `src/settings/envs.py`).

| Variable                   | Default                                             | Purpose                                                   |
| -------------------------- | --------------------------------------------------- | --------------------------------------------------------- |
| `HOST`                     | `0.0.0.0`                                           | Address the API binds to                                  |
| `PORT`                     | `3000`                                              | API port                                                  |
| `DATABASE_HOST`            | `localhost`                                         | Postgres host (`postgres` inside compose)                 |
| `DATABASE_PORT`            | `5432`                                              | Postgres port                                             |
| `DATABASE_USERNAME`        | `postgres`                                          | Postgres user                                             |
| `DATABASE_PASSWORD`        | `postgres`                                          | Postgres password. Special characters are safe            |
| `DATABASE_DB`              | `app_db`                                            | Database name                                             |
| `DUCKLING_PORT`            | `8000`                                              | Host port compose publishes Duckling on                   |
| `DUCKLING_URL`             | `http://localhost:8000`                             | Duckling base URL (`http://duckling:8000` inside compose) |
| `DUCKLING_TIMEOUT_SECONDS` | `5`                                                 | HTTP timeout for Duckling calls                           |
| `USE_CASE_PATH`            | `uses_cases/reservation_management/def.yaml`        | Default ontology for the offline CLIs (the server serves every use case) |
| `USE_CASES_DIR`            | `uses_cases`                                        | Filesystem registry of available use cases                |
| `ARTIFACTS_DIR`            | `artifacts`                                         | Root for versioned model artifacts and packages          |
| `MODEL_VERSIONS`           | `{}`                                                | Per-use-case version pins (JSON), e.g. `{"reservation_management": "v1.0.0"}` |
| `MAX_LOADED_VERSIONS`      | `4`                                                 | Non-active model versions kept in memory (least recently used evicted) |
| `FASTTEXT_MODEL_PATH`      | `models/lid.176.ftz`                                | FastText language identification model                    |
| `SPACY_MODELS`             | `{"en": "en_core_web_md", "fr": "fr_core_news_md"}` | spaCy model package per language (JSON)                   |
| `LANGUAGE_THRESHOLD`       | `0.80`                                              | Minimum relative EN/FR confidence for `detected`          |
| `LANGUAGE_FLOOR`           | `0.30`                                              | Minimum raw FastText score of the top language            |

## Project layout

```text
src/
  app/
    app.py              entry point (`uv run start`)
    server.py           FastAPI app factory + lifespan
    routes.py           /health, /ready
    readiness.py        dependency checks (Postgres, Duckling, model loading)
    language_services.py  loads the FastText detector and spaCy processor at startup
    api/                /v1 router and its HTTP schemas
    language/           layer 0: detection, processing (normalize + tokenize), capabilities
    core/
      contracts/        typed Pydantic contracts (entities, intents, slots, labels,
                        inference request/response, use-case ontology, dataset examples)
      interfaces.py     engine Protocols (LanguageDetector, LanguageProcessor, EntityExtractor,
                        IntentClassifier)
      exceptions.py
    persistence/db.py   SQLAlchemy base, engine and session factories
    use_cases/loader.py load + validate a use-case YAML
  settings/             pydantic-settings configuration
uses_cases/
  <use-case>/
    def.yaml                     use-case definitions: intents, entities, labels, slots
    <language>/
      train.yaml                 annotated training dataset
      eval.yaml                  annotated evaluation dataset
artifacts/
  <use-case>/<model-version>/    versioned classifiers and slot models
migrations/             Alembic migrations (baseline only)
tests/
  unit/                 fast tests, run by default
  integration/          need docker compose services
docs/superpowers/       design docs and implementation plans
TECHNICAL_SPECS.md      full architecture specification
```

## Use cases & datasets

A **use case** is one YAML ontology, for example `uses_cases/reservation_management/def.yaml`, declaring:

- **intents**, for example `reservation.create`, `reservation.cancel`, `policy.inquiry`, `feedback.submit`
- **entities**, the values copied from the message (customer name, phone, date, time, party size, booking reference, ...)
- **labels**, message-level values from a fixed list (`policy_topic`, `modification_field`)
- **slots**, which entities each intent needs, and which are required

`load_use_case()` validates the cross-references: a slot can only accept declared entities, slots can only belong to declared intents, and names must be unique.

**Datasets** live under each registered use case in language folders (`uses_cases/<use-case>/<language>/`), with files named `train.yaml` and `eval.yaml`. For example, reservation data lives in `uses_cases/reservation_management/en/`, `uses_cases/reservation_management/fr/`, and `uses_cases/reservation_management/ar/`. Annotated values come in three kinds:

| Kind             | Example                                                         | Has offsets?                                       |
| ---------------- | --------------------------------------------------------------- | -------------------------------------------------- |
| Span             | `customer_name: "John Smith"`, `feedback_text` (an exact quote) | yes: `start`/`end`, and `text[start:end] == value` |
| Span with a role | `previous_value: "3"` / `new_value: "5"` in a modification      | yes                                                |
| Label            | `policy_topic: dress_code`                                      | no                                                 |

Every dataset declares a fixed `reference_time` and timezone, so expected values for relative dates ("tomorrow") stay correct over time. Supported languages are **English and French**. The `ar/` data is kept for later.

The evaluation CLI accepts an ontology path with `--use-case` and an optional `--version`; absent an explicit version it uses the use case's `MODEL_VERSIONS` pin or the latest complete artifact version. It reads each configured language's `eval.yaml` from the same use-case directory as that ontology. The synchronous `POST /v1/evaluate?model=<use_case>[:<version>]` endpoint evaluates one model version, addressed like `/v1/parse`: a bare name or `latest` means the active version. `calibrate` (query, default `true`) also calibrates thresholds:

```bash
curl -s -X POST 'localhost:3000/v1/evaluate?model=reservation_management:20261202T134501123456Z&calibrate=false'
```

It returns the same report as the CLI and uses the configured `ARTIFACTS_DIR` and Duckling service. It returns `404` when the use case, dataset, or model version is missing, and `422` when the reference or the ontology is invalid. `GET /v1/models` lists every servable model as a `<use_case>:<version>` reference with its `active` and `loaded` flags; it is not a training-job registry.

## Development

```bash
uv run pytest                     # unit tests
docker compose up -d              # then the integration tests:
DATABASE_HOST=localhost DUCKLING_URL=http://localhost:8000 uv run pytest -m integration
uv run ruff check src tests       # lint
uv run mypy src                   # type-check (strict)
uv run alembic revision -m "..."  # new migration
uv run alembic upgrade head       # apply migrations (set DATABASE_HOST=localhost on the host)
```

## Docs

- [`ARCHITECTURE.md`](ARCHITECTURE.md): the layers and how slots are learned
- [`ROADMAP.md`](ROADMAP.md): build order, data targets, open decisions
- [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md): contracts and requirements (v0.2)
- [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md): how to annotate datasets
- [`docs/superpowers/specs/`](docs/superpowers/specs/): design docs per piece of work
- [`docs/superpowers/plans/`](docs/superpowers/plans/): implementation plans
