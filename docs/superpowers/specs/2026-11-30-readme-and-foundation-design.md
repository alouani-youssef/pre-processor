# README rebuild + Phase 1 (Foundation): Design

Date: 2026-11-30
Status: Draft, awaiting approval
Source of truth for the architecture: `TECHNICAL_SPECS.md` (cited as "spec §N")

## 1. Intent and why

Pre-Processor is a reusable, trainable NLU engine. It turns a free-text message into a structured result: language, intent, entities and validated slots. It is trained for one use case at a time (spec §1).

This piece of work does two things:

1. **Rebuild `README.md`** (currently empty) so the repo explains what the engine is, how to run it, and where the project stands.
2. **Deliver Phase 1 of the roadmap (Foundation, spec §12)**: the stable base every later phase builds on, meaning dependencies, configuration, core contracts, database wiring and test conventions.

The roadmap order follows the spec exactly (the owner chose this over a vertical slice). Sprint 1's extraction work (Duckling client, dictionary/pattern extractors, aggregator) is the **next** design. It is not part of this one.

## 2. Context and decisions already made (with the owner)

| Topic | Decision |
|---|---|
| First use case | Restaurant reservation messages (`reservation_management`): short, chat-style |
| Languages | English + French. Arabic data exists in `use_cases/ar/` but is **out of scope** |
| Intents (10) | `reservation.{create,check_in,modify,cancel,status,availability}`, `policy.{inquiry,cancellation}`, `feedback.{submit,inquiry}` |
| Python | **3.12** (needed by FastText) |
| Language detection | FastText via `fasttext-numpy2-wheel` (full train + predict, NumPy 2 compatible) |
| DB driver / settings | psycopg 3 + pydantic-settings (replace psycopg2 + python-dotenv + dataclass) |
| Duckling | Already in `docker-compose.yaml` as `rasa/duckling` |
| Package layout | Keep `src/app/` and `src/settings/`. The spec §11 `src/nlu/` tree is guidance, not mandatory |
| Use-case definitions | YAML in `use_cases/` is the source of truth. The DB mirrors versions later (DB sync is not part of Phase 1) |
| Annotated value kinds | Three kinds (see §5.3): **span** entities, **role-on-span** (previous/new), **message-level labels** |
| Datasets | The owner maintains them (fixing eval offsets, adding `reference_time`, growing eval size) |

## 3. Goals, non-goals, anti-goals

**Goals**
- A README a newcomer can follow from clone to a running `/health` in under 10 minutes (Docker or local uv).
- `uv sync` and `docker compose up` both work on Python 3.12, with the full spec §10 dependency set.
- Typed core contracts (Pydantic) for everything that crosses engine boundaries: entity, intent, slot, inference request/response, use-case ontology, dataset example.
- The reservation use-case ontology exists as YAML and loads + validates through those contracts.
- Settings via pydantic-settings. Postgres via SQLAlchemy 2 + psycopg 3. Alembic configured with a baseline migration.
- A test suite (pytest, ruff, mypy) that runs green, with unit tests separated from integration tests that need Postgres/Duckling.

**Non-goals (this piece)**
- Any extraction, classification or language-processing logic (Phases 2+).
- Downloading FastText `lid.176` or spaCy models (Phase 2).
- Domain tables (use cases, datasets, models). These arrive with the phase that owns them.
- Syncing YAML use cases into Postgres.
- Fixing or restructuring dataset files (owner-owned).
- CI pipeline.

**Anti-goals (this would be a failure even if it "works")**
- Empty package scaffolding for every spec §11 directory (spec §11 explicitly forbids this).
- Contracts shaped like HTTP responses or Duckling responses (spec §8, §14.6).
- Hidden reliance on the machine clock or global mutable config (spec §13.4, §14.13).
- A README that describes features as if they exist. Status must be honest.

## 4. Approaches considered

| Approach | Summary | Trade-off |
|---|---|---|
| **A. Follow spec order (chosen)** | Phase 1 foundation, then Sprint 1 extraction, datasets at Phase 4 | Cleanest dependency order, but no metrics for a while |
| B. Thin vertical slice | Rough end-to-end English pipeline first, then deepen | Metrics in week one, but skips shared contracts, so lots of rework |
| C. Foundation + early dataset loader | Phase 1 plus a YAML dataset validator used as a harness | Early regression harness. Not chosen: the owner keeps datasets in their own hands for now |

The owner picked **A**.

## 5. Design

### 5.1 README.md

Sections, in order:
1. **Title + one-paragraph pitch**: what it is, and what it is not (no LLMs, no conversation management; spec §1.3).
2. **Example**: one English and one French reservation message with the target structured response (spec §8.2 shape), labelled as the *target* contract.
3. **How it works**: the spec §2.3 pipeline diagram (shortened), plus the three-concerns summary (language / domain / training).
4. **Status / roadmap**: the 8 phases from spec §12 as a checklist, with Phase 1 marked as in progress, and the MVP definition linked (spec §16).
5. **Quickstart**: Docker (`cp .env.example .env && docker compose up`) and local (`uv sync`, `uv run start`), then `curl localhost:3000/health`. Includes a note on Apple Silicon (FastText compiles from source and needs Xcode CLT).
6. **Configuration**: a table of every env var in `.env.example`, with its default and purpose.
7. **Project layout**: the *actual* tree, not the aspirational one.
8. **Use cases & datasets**: where they live, the three value kinds, `reference_time`, and the languages in scope.
9. **Development**: tests, lint, type-check commands, and how to create an Alembic migration.
10. **Docs**: links to `TECHNICAL_SPECS.md` and `docs/superpowers/specs/`.

The README is updated again at the end of Phase 1 so the status and layout match reality.

### 5.2 Environment & tooling

- `pyproject.toml`
  - `requires-python = ">=3.12,<3.13"`. `fasttext-numpy2-wheel` has no wheels above cp312, so the range is capped to keep `uv lock` honest.
  - Real `description`. Keep distribution/module name `app`.
  - Dependencies, per spec §10: `fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy`, `psycopg[binary]`, `alembic`, `httpx`, `fasttext-numpy2-wheel`, `spacy`, `scikit-learn`, `numpy`, `scipy`, `joblib`, `rapidfuzz`, `pyyaml`, `phonenumbers`.
  - Remove `psycopg2-binary` and `python-dotenv`.
  - Dev group: `pytest`, `pytest-cov`, `ruff`, `mypy`, `types-PyYAML`.
  - Tool config: ruff (line length, import sorting), mypy (strict on `src/`), pytest markers `integration`.
  - `src/settings` must be importable when the project is installed. With uv_build, either declare both modules or move settings under `app`. **Builder's call**, with one constraint: `from settings import settings` style imports keep working, or are updated everywhere.
- `.python-version` → `3.12` (already done by the owner).
- `uv.lock` regenerated.
- **Dockerfile**: `python:3.12-slim` in both stages. `uv sync --frozen --no-dev --no-install-project` in the builder stage, because `src/` isn't copied yet at that point. Use a pinned uv version.
- **docker-compose**: pin Duckling to `rasa/duckling:0.2.0.2-r4` instead of `latest`.

### 5.3 Core contracts (`src/app/core/contracts/`)

Pydantic v2 models. Frozen where they represent results. No FastAPI or SQLAlchemy imports. Grouped by file:

- `language.py`: `LanguageCode` (Literal `"en" | "fr"`, extensible via the capability registry later), `DetectedLanguage(code, confidence)`.
- `entities.py`: `Entity(type, raw, value, start, end, extractor, confidence: float | None, role: Literal["previous","new"] | None, metadata)`, per spec §4.4 plus `role`. Validation: `0 <= start < end`.
- `intents.py`: `IntentCandidate(name, confidence)`, `IntentPrediction(intent: IntentCandidate | None, candidates)`. `None` means unknown intent.
- `slots.py`: `SlotStatus` enum (spec §6.3), `SlotValue(value, type, required, status, source)`.
- `labels.py`: `MessageLabel(name, value)` for message-level labels (`policy_topic`, `modification_field`, ...).
- `inference.py`: `InferenceRequest` (spec §8.1, with `reference_time` and `timezone` **required**, so there is no implicit clock), `InferenceResponse` (spec §8.2, plus `labels`). This is the public contract only. Engines return their own internal types.
- `use_case.py`: the ontology schema:
  - `UseCase(name, version, languages, intents, entities, labels, slots)`
  - `EntityDefinition(name, kind: Literal["span"], type, extractor_hint)`. Types distinguish `date` and `time` explicitly (spec §7.2 note).
  - `LabelDefinition(name, allowed_values)`
  - `SlotDefinition(name, type, required, accepted_entities, accepts_roles, default, validation)`
  - Cross-validation: every slot's `accepted_entities` exist, every intent named in `slots` exists, and every language is a supported `LanguageCode`.
- `dataset.py`: `DatasetExample(id, text, intent, entities: list[AnnotatedSpan | AnnotatedLabel])`, where `AnnotatedSpan` has `start`/`end`/`value`/`normalized?`/`role?`, and `AnnotatedLabel` has no offsets. A validator checks `text[start:end] == value`. This is a *schema only* in Phase 1. Loading and validating the actual dataset files is Phase 4.

Engine interfaces (`src/app/core/interfaces.py`): `typing.Protocol`s for `EntityExtractor.extract(text, ctx) -> list[Entity]`, `IntentClassifier.predict(text, ctx) -> IntentPrediction`, `LanguageDetector.detect(text) -> DetectedLanguage`. `ctx` is a frozen `ProcessingContext(language, reference_time, timezone, locale)`. No implementations yet.

Exceptions (`src/app/core/exceptions.py`): `PreProcessorError` base, plus `ConfigurationError`, `UseCaseValidationError`, `ExternalServiceError` (for Duckling later).

### 5.4 Reservation ontology

`use_cases/reservation_management.yaml`. It sits beside the owner's `en/ fr/ ar/` dataset folders, which are not moved. Its content is derived from the dataset files:
- 10 intents (§2)
- span entities: `customer_name`, `phone`, `email`, `party_size`, `booking_date`, `booking_time`, `booking_reference`, `special_request`, `cancellation_reason`, `feedback_text`, `feedback_rating`, `reservation_status`
- roles `previous`/`new`
- labels: `modification_field`, `policy_topic`
- slots per intent

The builder drafts it, and the **owner reviews the intent→slot mapping** before it is final.

Notes from checking the data (2026-11-30, train sets):
- The datasets annotate before/after values as `type: previous_value` / `new_value`. The contracts model them as a span with `role`. Mapping between the two is the Phase 4 loader's job. *(Builder's call; no data change required.)*
- `reservation_status` is a span in the data, written in the message's language ("confirmed", "confirmée", "validée"). The ontology keeps it as a span whose `value` is normalized to a fixed list (`confirmed`, `pending`, ...).
- `feedback_text` is a **span**: the exact passage copied from the message, with offsets. The engine is extractive and must not paraphrase (spec §1.3). The current summaries (17/26 EN, 18/26 FR train examples) will be replaced with source spans by the owner. *(Decided by the owner, 2026-11-30.)*
- `policy_topic` and `modification_field` are labels in about 95% of examples, with a few annotated as spans. The ontology treats both as labels. The owner aligns the stray span annotations when fixing datasets.

A loader (`src/app/use_cases/loader.py`) reads YAML → `UseCase`, and raises `UseCaseValidationError` with readable paths on failure.

### 5.5 Settings

`src/settings/envs.py` is rewritten as `BaseSettings`. It keeps the existing env var names (`HOST`, `PORT`, `DATABASE_*`, `DUCKLING_URL`), adds `DUCKLING_TIMEOUT_SECONDS`, `USE_CASE_PATH` and `ARTIFACTS_DIR`, and reads `.env`. `database_url` uses `postgresql+psycopg://`. Settings are obtained via a cached `get_settings()` function, not mutated globals. A module-level `settings` may remain for the entry point. `.env.example` is updated to match.

### 5.6 Persistence

- `src/app/persistence/db.py`: engine + `sessionmaker` built from settings, a `Base` (SQLAlchemy 2 `DeclarativeBase`) with a naming convention for constraints.
- Alembic in the repo root (`alembic.ini`, `migrations/`). `env.py` reads the URL from settings, never from `alembic.ini`. One **empty baseline revision**.
- No domain tables.

### 5.7 API

- Keep `create_app()` and `/health` (liveness, no dependencies).
- Add `/ready`: checks DB connectivity (`SELECT 1`) and Duckling reachability, and returns 503 with per-dependency status on failure. Business logic stays out of route handlers (spec §14.3). The checks live in a small service function.

### 5.8 Tests

```
tests/
  unit/          contracts, use-case loader (incl. the real reservation YAML), settings
  integration/   @pytest.mark.integration: DB connect + alembic upgrade, /ready against compose services
  fixtures/
```

`uv run pytest` runs the unit tests by default. Integration tests are opt-in (`-m integration`).

## 6. Constraints

- Spec §14 engineering standards apply in full.
- No new infrastructure beyond Postgres + Duckling (spec §10).
- Don't move or edit dataset files under `use_cases/{en,fr,ar}/`.
- Git: no commits or pushes unless the owner asks. When committing, no Claude/co-author trailers.

## 7. Risks

- **FastText on Apple Silicon**: there's no macOS arm64 wheel, so `uv sync` compiles it from source. Xcode is present, so this is expected to work. If it fails, document Docker-only development and record that in the README.
- **spaCy and NumPy version compatibility on 3.12** with the pinned FastText build: resolve and verify during `uv lock`.

## 8. Done when

1. `uv sync` succeeds locally, and `docker compose up` brings up app + postgres + duckling healthy.
2. `GET /health` → 200. `GET /ready` → 200 with all deps up, and 503 when Duckling is stopped.
3. `uv run alembic upgrade head` succeeds against compose Postgres.
4. `use_cases/reservation_management.yaml` loads into `UseCase`, and invalid variants fail with clear errors.
5. `uv run pytest`, `uv run ruff check`, `uv run mypy src` are all green.
6. The README follows §5.1 and accurately reflects the repo state.

## 9. Left to the builder

- Exact module split inside `src/app/core/contracts/`.
- How `src/settings` is packaged (see §5.2 constraint).
- Ruff rule set (default + isort + pyupgrade is a sensible start).
- Wording and diagrams in the README.

## 10. Next designs (not this one)

Sprint 1: Duckling adapter, pattern extractor (phone/email/booking reference), dictionary extractor, entity aggregation, golden tests. Then the Phase 2 Language Server (FastText `lid.176`, normalization with offset mapping, spaCy `en_core_web_sm` / `fr_core_news_sm`, which `customer_name` needs).
