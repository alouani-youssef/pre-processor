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
    { "type": "party_size", "raw": "3", "value": 3, "start": 17, "end": 18,
      "extractor": "duckling", "confidence": null, "role": null, "metadata": {} }
  ],
  "slots": {
    "party_size":    { "value": 3, "type": "number", "required": true, "status": "filled", "source": "entity" },
    "booking_date":  { "value": "2026-12-01", "type": "date", "required": true, "status": "filled", "source": "entity" },
    "booking_time":  { "value": "20:00", "type": "time", "required": true, "status": "filled", "source": "entity" },
    "customer_name": { "value": null, "type": "person", "required": true, "status": "missing", "source": null }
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
- [ ] **Phase 2: Language Server.** FastText detection, normalization with offset mapping, spaCy tokenization, capability registry.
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
curl localhost:3000/ready    # 200 when Postgres and Duckling respond, 503 otherwise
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

## Configuration

All settings are read from environment variables, then from `.env` (see `src/settings/envs.py`).

| Variable | Default | Purpose |
|---|---|---|
| `HOST` | `0.0.0.0` | Address the API binds to |
| `PORT` | `3000` | API port |
| `DATABASE_HOST` | `localhost` | Postgres host (`postgres` inside compose) |
| `DATABASE_PORT` | `5432` | Postgres port |
| `DATABASE_USERNAME` | `postgres` | Postgres user |
| `DATABASE_PASSWORD` | `postgres` | Postgres password. Special characters are safe |
| `DATABASE_DB` | `app_db` | Database name |
| `DUCKLING_PORT` | `8000` | Host port compose publishes Duckling on |
| `DUCKLING_URL` | `http://localhost:8000` | Duckling base URL (`http://duckling:8000` inside compose) |
| `DUCKLING_TIMEOUT_SECONDS` | `5` | HTTP timeout for Duckling calls |
| `USE_CASE_PATH` | `use_cases/reservation_management.yaml` | Active use-case ontology |
| `ARTIFACTS_DIR` | `artifacts` | Where model packages will be written (later phases) |
| `FASTTEXT_MODEL_PATH` | `models/lid.176.ftz` | FastText language identification model |
| `SPACY_MODELS` | `{"en": "en_core_web_md", "fr": "fr_core_news_md"}` | spaCy model package per language (JSON) |

## Project layout

```text
src/
  app/
    app.py              entry point (`uv run start`)
    server.py           FastAPI app factory + lifespan
    routes.py           /health, /ready
    readiness.py        dependency checks (Postgres, Duckling)
    core/
      contracts/        typed Pydantic contracts (entities, intents, slots, labels,
                        inference request/response, use-case ontology, dataset examples)
      interfaces.py     engine Protocols (LanguageDetector, EntityExtractor, IntentClassifier)
      exceptions.py
    persistence/db.py   SQLAlchemy base, engine and session factories
    use_cases/loader.py load + validate a use-case YAML
  settings/             pydantic-settings configuration
use_cases/
  reservation_management.yaml   ontology: intents, entities, labels, slots
  en/  fr/                      annotated train/eval datasets
  ar/                           Arabic datasets (out of scope for now)
migrations/             Alembic migrations (baseline only)
tests/
  unit/                 fast tests, run by default
  integration/          need docker compose services
docs/superpowers/       design docs and implementation plans
TECHNICAL_SPECS.md      full architecture specification
```

## Use cases & datasets

A **use case** is one YAML ontology, for example `use_cases/reservation_management.yaml`, declaring:

- **intents**, for example `reservation.create`, `reservation.cancel`, `policy.inquiry`, `feedback.submit`
- **entities**, the values copied from the message (customer name, phone, date, time, party size, booking reference, ...)
- **labels**, message-level values from a fixed list (`policy_topic`, `modification_field`)
- **slots**, which entities each intent needs, and which are required

`load_use_case()` validates the cross-references: a slot can only accept declared entities, slots can only belong to declared intents, and names must be unique.

**Datasets** live in one folder per language (`use_cases/en/`, `use_cases/fr/`), with a train and an eval file each. Annotated values come in three kinds:

| Kind | Example | Has offsets? |
|---|---|---|
| Span | `customer_name: "John Smith"`, `feedback_text` (an exact quote) | yes: `start`/`end`, and `text[start:end] == value` |
| Span with a role | `previous_value: "3"` / `new_value: "5"` in a modification | yes |
| Label | `policy_topic: dress_code` | no |

Every dataset declares a fixed `reference_time` and timezone, so expected values for relative dates ("tomorrow") stay correct over time. Supported languages are **English and French**. The `ar/` data is kept for later.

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
