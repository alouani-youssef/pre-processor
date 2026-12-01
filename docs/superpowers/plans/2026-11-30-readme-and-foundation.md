# README Rebuild + Phase 1 Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Pre-Processor a stable foundation (Python 3.12 toolchain, settings, typed core contracts, use-case ontology + loader, Postgres/Alembic, readiness endpoint, tests) and a README that honestly describes it.

**Architecture:** Modular monolith in `src/app` (plus the top-level `src/settings` package). Contracts are framework-free Pydantic v2 models under `app.core.contracts`. Engine interfaces are `typing.Protocol`s with no implementations yet. Persistence and HTTP sit at the edges and depend on the core, never the reverse.

**Tech Stack:** Python 3.12, uv 0.12.19 / uv_build, FastAPI, Pydantic v2, pydantic-settings, SQLAlchemy 2 + psycopg 3, Alembic, httpx, PyYAML, pytest, ruff, mypy. The full spec §10 ML stack is installed but not used yet.

**Spec:** `docs/superpowers/specs/2026-11-30-readme-and-foundation-design.md` (architecture: `TECHNICAL_SPECS.md`)

## Global Constraints

- `requires-python = ">=3.12,<3.13"`. Docker base image `python:3.12-slim`.
- Language detector package: `fasttext-numpy2-wheel` (not `fasttext`, not `fasttext-wheel`).
- DB driver `psycopg[binary]` (v3). SQLAlchemy URL scheme `postgresql+psycopg://`. No `psycopg2`, no `python-dotenv`.
- Supported languages: `"en"`, `"fr"` only. `use_cases/ar/` is out of scope.
- Duckling image pinned to `rasa/duckling:0.2.0.2-r4`.
- No business logic in route handlers. No FastAPI/SQLAlchemy imports in `app.core`.
- No implicit clock: anything time-relative takes `reference_time` (timezone-aware) + `timezone`.
- Do not move or edit files under `use_cases/reservation/en|fr|ar/` (owner-maintained datasets).
- Do not create empty packages for future phases.
- Git: work on branch `feat/phase-1-foundation`. Commit messages must not contain Co-authored-by trailers or any mention of Claude.
- **Before Task 1:** the owner's current uncommitted work (Dockerfile, compose, `src/`, `use_cases/`, `AGENTS.md`, `.env.example`, `TECHNICAL_SPECS.md`, docs) must be committed by the owner, or committed with the owner's explicit OK, so that the branch starts clean.

## Review Focus

1. **A database password containing `@`, `:`, `/` or `%`.** `database_url` must still connect, and Alembic must not choke on `%`. → Task 2 test `test_database_url_escapes_special_characters`. Task 6 builds the Alembic engine from settings, never via `config.set_main_option`.
2. **A naive datetime or a bogus timezone in an inference request.** Expected: validation error, never a silent fallback to the server clock. → Task 3 tests `test_request_rejects_naive_reference_time`, `test_request_rejects_unknown_timezone`.
3. **A detector reporting a language we don't support (e.g. `ar`).** `DetectedLanguage` must hold it, because an unsupported language is information, not a crash. → Task 3 test `test_detected_language_accepts_unsupported_code`.
4. **A typo in the ontology YAML** (slot referencing an unknown entity, or slots for an undeclared intent). The loader must name the bad path, not crash with a KeyError. → Task 5 tests `test_loader_reports_unknown_entity_with_path`, `test_loader_missing_file`.
5. **Postgres or Duckling down or hanging when `/ready` is called.** Must answer 503 within a few seconds, not hang. → Task 7 tests `test_ready_returns_503_when_duckling_down`, `test_check_database_fails_fast`.

---

## File Map

| Path                                                                                   | Responsibility                                            |
| -------------------------------------------------------------------------------------- | --------------------------------------------------------- |
| `pyproject.toml`, `uv.lock`, `Dockerfile`, `docker-compose.yaml`, `.env.example`       | Toolchain, deps, runtime (Task 1–2)                       |
| `src/settings/envs.py`, `src/settings/__init__.py`                                     | `Settings` (pydantic-settings), `get_settings()` (Task 2) |
| `src/app/app.py`                                                                       | Entry point (`main`), uses `get_settings()` (Task 2)      |
| `src/app/core/contracts/{language,entities,intents,slots,labels,context,inference}.py` | Runtime contracts (Task 3)                                |
| `src/app/core/interfaces.py`, `src/app/core/exceptions.py`                             | Engine Protocols, exception hierarchy (Task 3)            |
| `src/app/core/contracts/{use_case,dataset}.py`                                         | Ontology + dataset-example schemas (Task 4)               |
| `use_cases/reservation_management.yaml`, `src/app/use_cases/loader.py`                 | Reservation ontology + loader (Task 5)                    |
| `src/app/persistence/db.py`, `alembic.ini`, `migrations/`                              | DB wiring + baseline migration (Task 6)                   |
| `src/app/readiness.py`, `src/app/routes.py`, `src/app/server.py`                       | Readiness service + `/ready` (Task 7)                     |
| `README.md`                                                                            | Docs (Task 8)                                             |
| `tests/unit/…`, `tests/integration/…`                                                  | Tests per task                                            |

---

### Task 1: Toolchain, dependencies, Docker

**Files:**

- Modify: `pyproject.toml`, `Dockerfile`, `docker-compose.yaml`
- Regenerate: `uv.lock`
- Test: `tests/unit/test_dependencies.py`

**Interfaces:**

- Produces: an installable project where `import app`, `import settings` and every spec §10 library import under Python 3.12. The pytest marker `integration` exists and is deselected by default.

- [ ] **Step 1: Write the failing test** `tests/unit/test_dependencies.py`

```python
import importlib, sys
import pytest

def test_python_is_312():
    assert sys.version_info[:2] == (3, 12)

@pytest.mark.parametrize("module", [
    "fastapi", "pydantic", "pydantic_settings", "sqlalchemy", "psycopg", "alembic",
    "httpx", "fasttext", "spacy", "sklearn", "numpy", "scipy", "joblib",
    "rapidfuzz", "yaml", "phonenumbers", "app", "settings",
])
def test_dependency_importable(module):
    importlib.import_module(module)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/unit/test_dependencies.py -q`
Expected: FAIL (e.g. `pytest` itself is missing, or `ModuleNotFoundError: pydantic_settings`).

- [ ] **Step 3: Update `pyproject.toml`**

- `description = "Trainable, extractive NLU engine: language, intent, entities and slots from free text."`
- `requires-python = ">=3.12,<3.13"`
- `dependencies`: drop `psycopg2-binary` and `python-dotenv`. Use `uv add` for `pydantic pydantic-settings "psycopg[binary]" alembic httpx fasttext-numpy2-wheel spacy scikit-learn numpy scipy joblib rapidfuzz pyyaml phonenumbers "uvicorn[standard]"`.
- `uv add --dev pytest pytest-cov ruff mypy types-PyYAML`
- Add:

```toml
[tool.uv.build-backend]
module-name = ["app", "settings"]   # verified with uv_build 0.12.19: both land in the wheel

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-m 'not integration' --strict-markers"
markers = ["integration: needs docker compose services (postgres, duckling)"]

[tool.ruff]
line-length = 100
target-version = "py312"
[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B"]

[tool.mypy]
python_version = "3.12"
strict = true
plugins = ["pydantic.mypy"]
mypy_path = "src"
[[tool.mypy.overrides]]
module = ["fasttext.*"]
ignore_missing_imports = true
```

On Apple Silicon, `fasttext-numpy2-wheel` builds from its sdist (there is no macOS arm64 wheel). Xcode CLT is installed. If the build fails, stop and report it to the owner: the fallback (Docker-only development) is their decision.

- [ ] **Step 4: Sync and run the test**

Run: `uv sync && uv run pytest tests/unit/test_dependencies.py -q`
Expected: PASS (19 passed).

- [ ] **Step 5: Update `Dockerfile` and `docker-compose.yaml`**

- Dockerfile: both stages `FROM python:3.12-slim`. Replace `pip install uv` with `COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /uvx /bin/`. The builder stage runs `uv sync --frozen --no-dev --no-install-project`. Keep `PYTHONPATH=/app/src`.
- compose: `image: rasa/duckling:0.2.0.2-r4`.

- [ ] **Step 6: Verify the container builds and serves**

Run: `docker compose build app && docker compose up -d && sleep 5 && curl -s localhost:3000/health`
Expected: `{"status":"ok"}`. Then `docker compose down`.

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml uv.lock Dockerfile docker-compose.yaml tests/unit/test_dependencies.py
git commit -m "build: move to Python 3.12 and install the spec dependency set"
```

---

### Task 2: Settings with pydantic-settings

**Files:**

- Modify: `src/settings/envs.py`, `src/settings/__init__.py`, `src/app/app.py`, `.env.example`
- Test: `tests/unit/test_settings.py`

**Interfaces:**

- Consumes: Task 1 environment.
- Produces: `settings.Settings` (a `BaseSettings`) and `settings.get_settings() -> Settings` (`functools.lru_cache`d). There is no module-level `settings` instance any more, and `src/app/app.py` calls `get_settings()`.
  - Fields (env var = upper-cased name, default): `host: str = "0.0.0.0"`, `port: int = 3000`, `database_host: str = "localhost"`, `database_port: int = 5432`, `database_username: str = "postgres"`, `database_password: SecretStr = SecretStr("postgres")`, `database_db: str = "app_db"`, `duckling_url: str = "http://localhost:8000"`, `duckling_timeout_seconds: float = 5.0` (`gt=0`), `use_case_path: Path = Path("use_cases/reservation_management.yaml")`, `artifacts_dir: Path = Path("artifacts")`.
  - `model_config = SettingsConfigDict(env_file=".env", extra="ignore")`
  - Property `database_url -> sqlalchemy.engine.URL`, built with `URL.create("postgresql+psycopg", ...)`. Returning a `URL` object, not a string, is what makes passwords with special characters safe.

- [ ] **Step 1: Write the failing tests** `tests/unit/test_settings.py`

Use `monkeypatch.setenv` and `Settings(_env_file=None)` so the local `.env` never leaks into tests.

```python
def test_defaults(monkeypatch): ...
    # s.port == 3000, s.duckling_timeout_seconds == 5.0,
    # s.use_case_path == Path("use_cases/reservation_management.yaml")
def test_reads_env_vars(monkeypatch):
    # PORT=8080, DATABASE_HOST=db, DUCKLING_URL=http://duck:8000 -> fields match
def test_database_url_uses_psycopg3(monkeypatch):
    assert s.database_url.drivername == "postgresql+psycopg"
def test_database_url_escapes_special_characters(monkeypatch):
    # DATABASE_PASSWORD="p@ss:w/rd%1"
    assert s.database_url.password == "p@ss:w/rd%1"
    assert "p%40ss%3Aw%2Frd%251" in s.database_url.render_as_string(hide_password=False)
def test_password_hidden_in_repr(monkeypatch):
    assert "p@ss" not in repr(s)
def test_rejects_non_positive_timeout(monkeypatch):
    # DUCKLING_TIMEOUT_SECONDS=0 -> pydantic.ValidationError
def test_get_settings_is_cached():
    assert get_settings() is get_settings()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/test_settings.py -q`
Expected: FAIL (the dataclass has no `duckling_timeout_seconds`, `database_url` is a str, etc.).

- [ ] **Step 3: Rewrite `src/settings/envs.py`** per the Interfaces block. Export `Settings` and `get_settings` from `src/settings/__init__.py`. Update `src/app/app.py` `main()` to `s = get_settings()`. Add `DUCKLING_TIMEOUT_SECONDS=5`, `USE_CASE_PATH=use_cases/reservation_management.yaml` and `ARTIFACTS_DIR=artifacts` to `.env.example`, under the existing section style.

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/unit -q && uv run ruff check src tests && uv run mypy src`
Expected: all pass, no lint or type errors.

- [ ] **Step 5: Commit**

```bash
git add src/settings src/app/app.py .env.example tests/unit/test_settings.py
git commit -m "feat(settings): load configuration with pydantic-settings and psycopg 3 URL"
```

---

### Task 3: Runtime contracts, interfaces, exceptions

**Files:**

- Create: `src/app/core/__init__.py`, `src/app/core/contracts/__init__.py`, `src/app/core/contracts/{language,entities,intents,slots,labels,context,inference}.py`, `src/app/core/interfaces.py`, `src/app/core/exceptions.py`
- Test: `tests/unit/core/test_contracts.py`

**Interfaces:**

- Produces (all Pydantic v2 `BaseModel`, `model_config = ConfigDict(frozen=True, extra="forbid")`, unless noted):
  - `language.py`: `LanguageCode = Literal["en", "fr"]`. `SUPPORTED_LANGUAGES: tuple[LanguageCode, ...] = ("en", "fr")`. `DetectedLanguage(code: str, confidence: float | None)`. `code` is a plain `str` (an ISO 639-1-ish code; may be unsupported). Confidence, when set, must be in [0, 1].
  - `entities.py`: `EntityRole = Literal["previous", "new"]`. `Entity(type: str, raw: str, value: Any, start: int (ge=0), end: int, extractor: str, confidence: float | None = None (0..1), role: EntityRole | None = None, metadata: dict[str, Any] = {})`. A model validator requires `end > start`.
  - `intents.py`: `IntentCandidate(name: str, confidence: float (0..1))`. `IntentPrediction(intent: IntentCandidate | None, candidates: list[IntentCandidate])`. `intent=None` means unknown intent. A validator requires that a non-None `intent` appears in `candidates`.
  - `slots.py`: `SlotStatus(StrEnum)` with the values `empty, filled, missing, ambiguous, invalid, needs_confirmation` (lowercase strings, spec §6.3/§8.2). `SlotSource = Literal["entity", "label", "default"]`. `SlotValue(value: Any = None, type: str, required: bool, status: SlotStatus, source: SlotSource | None = None)`.
  - `labels.py`: `MessageLabel(name: str, value: str)`.
  - `context.py`: `ProcessingContext(language: LanguageCode, reference_time: AwareDatetime, timezone: str, locale: str)`. `timezone` is validated with `zoneinfo.ZoneInfo`.
  - `inference.py`: `InferenceOptions(include_entities: bool = True, include_slots: bool = True, include_intents: bool = True)`. `InferenceRequest(text: str, language: LanguageCode | None = None, reference_time: AwareDatetime, timezone: str, options: InferenceOptions = InferenceOptions())`. `text` is stripped for the emptiness check only, and the original is preserved. `timezone` is validated as in `ProcessingContext`. `ResponseMetadata(model_version: str | None, processing_time_ms: float (ge=0))`. `InferenceResponse(text: str, language: DetectedLanguage, intent: IntentCandidate | None, intents: list[IntentCandidate], entities: list[Entity], slots: dict[str, SlotValue], labels: list[MessageLabel], missing_slots: list[str], metadata: ResponseMetadata)`. The request is not frozen.
  - Share the timezone validator: `validate_timezone(value: str) -> str` in `context.py`, imported by `inference.py`.
  - `exceptions.py`: `PreProcessorError(Exception)`. Subclasses `ConfigurationError`, `UseCaseValidationError`, `ExternalServiceError`.
  - `interfaces.py` (`typing.Protocol`, runtime_checkable not needed): `LanguageDetector.detect(self, text: str) -> DetectedLanguage`, `EntityExtractor.name: str` + `extract(self, text: str, ctx: ProcessingContext) -> list[Entity]`, `IntentClassifier.predict(self, text: str, ctx: ProcessingContext) -> IntentPrediction`.

- [ ] **Step 1: Write the failing tests** `tests/unit/core/test_contracts.py`

```python
def test_entity_matches_spec_example():
    e = Entity(type="number", raw="3", value=3, start=18, end=19, extractor="duckling")
    assert e.confidence is None and e.role is None
def test_entity_rejects_empty_or_reversed_span():      # end <= start -> ValidationError
def test_entity_rejects_negative_start():
def test_entity_accepts_role():                         # role="previous" ok; role="old" -> error
def test_detected_language_accepts_unsupported_code():
    assert DetectedLanguage(code="ar", confidence=0.97).code == "ar"
def test_intent_prediction_unknown():
    assert IntentPrediction(intent=None, candidates=[]).intent is None
def test_intent_prediction_intent_must_be_a_candidate():   # -> ValidationError
def test_slot_status_serializes_lowercase():
    assert SlotValue(value=3, type="number", required=True, status=SlotStatus.FILLED,
                     source="entity").model_dump(mode="json")["status"] == "filled"
def test_request_requires_reference_time_and_timezone():   # omit either -> error
def test_request_rejects_naive_reference_time():           # datetime(2026,11,30,8) -> error
def test_request_rejects_unknown_timezone():               # "Mars/Olympus" -> error
def test_request_rejects_blank_text():                     # "   " -> error
def test_request_preserves_original_text():                # "  Book a table " kept verbatim
def test_request_rejects_unsupported_language():           # language="ar" -> error
def test_response_round_trips_json():
    # build InferenceResponse with spec §8.2 values; model_validate_json(r.model_dump_json()) == r
def test_contracts_are_frozen():                            # assigning e.start -> ValidationError
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/core -q`
Expected: FAIL (`ModuleNotFoundError: app.core`).

- [ ] **Step 3: Implement the modules** listed in Interfaces. Re-export the public names from `app/core/contracts/__init__.py`.

- [ ] **Step 4: Run the tests plus lint/type checks**

Run: `uv run pytest tests/unit -q && uv run ruff check src tests && uv run mypy src`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/app/core tests/unit/core
git commit -m "feat(core): add typed runtime contracts, engine interfaces and exceptions"
```

---

### Task 4: Use-case and dataset schemas

**Files:**

- Create: `src/app/core/contracts/use_case.py`, `src/app/core/contracts/dataset.py`
- Test: `tests/unit/core/test_use_case_schema.py`, `tests/unit/core/test_dataset_schema.py`

**Interfaces:**

- Consumes: `LanguageCode`, `EntityRole` (Task 3).
- Produces (frozen, `extra="forbid"`):
  - `EntityType = Literal["person", "phone", "email", "number", "date", "time", "reference", "text", "status"]`
  - `ExtractorHint = Literal["duckling", "pattern", "dictionary", "ner"]`
  - `IntentDefinition(name: str (pattern r"^[a-z_]+\.[a-z_]+$"), description: str | None = None)`
  - `EntityDefinition(name: str, kind: Literal["span"] = "span", type: EntityType, extractor_hint: ExtractorHint | None = None, allowed_values: list[str] | None = None)`
  - `LabelDefinition(name: str, allowed_values: list[str] (min_length=1))`
  - `SlotDefinition(name: str, accepted_entities: list[str] (min_length=1), required: bool = False, accepts_roles: list[EntityRole] = [], default: Any = None)`
  - `UseCase(name: str, version: int (ge=1), languages: list[LanguageCode] (min_length=1), intents: list[IntentDefinition], entities: list[EntityDefinition], labels: list[LabelDefinition] = [], slots: dict[str, list[SlotDefinition]])`. A model validator raises `ValueError` with these messages:
    - duplicate intent / entity / label names → `"duplicate intent name: <n>"` (and the same pattern for the others). Entity and label names share one namespace → `"name used by both an entity and a label: <n>"`
    - `slots` key not an intent → `"slots.<key>: unknown intent"`
    - accepted entity not declared → `"slots.<intent>.<slot>: unknown entity '<e>'"`
    - duplicate slot name within an intent → `"slots.<intent>: duplicate slot '<s>'"`
  - `UseCase.slots_for(intent: str) -> list[SlotDefinition]`, which returns `[]` for an intent without slots.
  - `dataset.py`: `AnnotatedSpan(type: str, value: str, start: int (ge=0), end: int, normalized: Any = None, role: EntityRole | None = None)`. `AnnotatedLabel(type: str, value: str, normalized: Any = None)`. `DatasetExample(id: str, text: str, intent: str, entities: list[AnnotatedSpan | AnnotatedLabel] = [])`. Spans are tried first, and `extra="forbid"` keeps a span from being parsed as a label. The validator checks `end <= len(text)` and `text[start:end] == value` → `"<id>: span <type> [<start>:<end>] is '<actual>', expected '<value>'"`.

- [ ] **Step 1: Write the failing tests**

```python
# test_use_case_schema.py: build a minimal valid dict fixture (1 language, 1 intent, 2 entities, 1 slot)
def test_minimal_use_case_is_valid():
def test_rejects_slot_with_unknown_entity():      # match="slots.reservation.create.party_size: unknown entity 'size'"
def test_rejects_slots_for_unknown_intent():      # match="slots.reservation.fly: unknown intent"
def test_rejects_duplicate_intent():
def test_rejects_entity_label_name_clash():
def test_rejects_duplicate_slot_in_intent():
def test_rejects_bad_intent_name():               # "BookTable" -> error
def test_rejects_unsupported_language():          # languages: ["ar"] -> error
def test_slots_for_unknown_intent_is_empty():

# test_dataset_schema.py
def test_span_offsets_must_match_text():          # spec §7.3 sentence, wrong end -> error naming the id
def test_span_beyond_text_is_rejected():
def test_label_without_offsets_is_accepted():     # {"type": "policy_topic", "value": "dress_code"}
def test_span_and_label_discriminated():          # entities[0] is AnnotatedSpan, entities[1] is AnnotatedLabel
def test_real_en_train_spans_parse():
    # load use_cases/reservation/en/reservation_management_train.yaml with yaml.safe_load; for every example whose
    # entities all carry start/end, DatasetExample.model_validate succeeds. Mark xfail(strict=False) with
    # reason="owner is still fixing datasets" if any fail; print the count.
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/core -q`
Expected: the new tests FAIL with an ImportError.

- [ ] **Step 3: Implement `use_case.py` and `dataset.py`** per Interfaces. Use one `model_validator(mode="after")` per model, and add the new names to the contracts `__init__`.

- [ ] **Step 4: Run the tests plus checks**

Run: `uv run pytest tests/unit -q && uv run ruff check src tests && uv run mypy src`
Expected: all pass (the real-data test may report xfail).

- [ ] **Step 5: Commit**

```bash
git add src/app/core/contracts tests/unit/core
git commit -m "feat(core): add use-case ontology and dataset example schemas"
```

---

### Task 5: Reservation ontology + loader

**Files:**

- Create: `use_cases/reservation_management.yaml`, `src/app/use_cases/__init__.py`, `src/app/use_cases/loader.py`
- Test: `tests/unit/use_cases/test_loader.py`

**Interfaces:**

- Consumes: `UseCase` (Task 4), `UseCaseValidationError` (Task 3).
- Produces: `load_use_case(path: Path) -> UseCase`. It raises `UseCaseValidationError` for a missing file (`"use case file not found: <path>"`), invalid YAML, a non-mapping top level, or a schema failure. The message contains the file path and each Pydantic error's `loc` joined with `.` plus its `msg`. No other exception types escape.

**Ontology content** (`name: reservation_management`, `version: 1`, `languages: [en, fr]`):

- intents: the 10 from the design §2.
- entities (name → type, hint): `customer_name`→person/ner, `phone`→phone/pattern, `email`→email/pattern, `party_size`→number/duckling, `booking_date`→date/duckling, `booking_time`→time/duckling, `booking_reference`→reference/pattern, `special_request`→text, `cancellation_reason`→text, `feedback_text`→text, `feedback_rating`→number/duckling, `reservation_status`→status/dictionary with `allowed_values: [confirmed, pending, waitlisted, cancelled, seated, unconfirmed]`.
- labels: `modification_field` with allowed values `[party_size, booking_date, booking_time, customer_name, email, phone, special_request]`. `policy_topic` with allowed values = every distinct `normalized`-else-`value` of `policy_topic` across `use_cases/{en,fr}/*.yaml` (52 values at time of writing; generate them, sort them, paste them in).
- slots (`*` = required). `prev/new` = two slots, `previous_value` (roles `[previous]`) and `new_value*` (roles `[new]`), each accepting `[party_size, booking_date, booking_time, customer_name, email, phone, special_request]`:

| intent                   | slots                                                                                                  |
| ------------------------ | ------------------------------------------------------------------------------------------------------ |
| reservation.create       | party_size*, booking_date*, booking_time*, customer_name*, phone, email, special_request               |
| reservation.check_in     | customer_name, booking_reference, party_size, booking_date, booking_time, special_request              |
| reservation.modify       | booking_reference\*, customer_name, prev/new                                                           |
| reservation.cancel       | booking_reference\*, customer_name, booking_date, booking_time, party_size, email, cancellation_reason |
| reservation.status       | booking_reference, customer_name, email, booking_date, booking_time, party_size, reservation_status    |
| reservation.availability | party_size*, booking_date*, booking_time, special_request                                              |
| policy.inquiry           | party_size, special_request                                                                            |
| policy.cancellation      | booking_date, party_size, previous_value (roles [previous]), new_value (roles [new], not required)     |
| feedback.submit          | feedback_text\*, feedback_rating, booking_date, booking_reference                                      |
| feedback.inquiry         | booking_reference, customer_name, email, booking_date, feedback_text                                   |

Each slot named after an entity accepts exactly that entity. Put a YAML comment at the top: `# Draft intent→slot mapping, pending owner review.`

- [ ] **Step 1: Write the failing tests** `tests/unit/use_cases/test_loader.py`

```python
def test_loads_reservation_ontology():
    uc = load_use_case(Path("use_cases/reservation_management.yaml"))
    assert uc.name == "reservation_management" and uc.languages == ["en", "fr"]
    assert len(uc.intents) == 10
    assert {s.name for s in uc.slots_for("reservation.create") if s.required} == \
        {"party_size", "booking_date", "booking_time", "customer_name"}
def test_ontology_covers_dataset_intents_and_types():
    # every intent in use_cases/{en,fr}/*train.yaml is declared; every annotated type is an entity,
    # a label, or previous_value/new_value
def test_loader_missing_file(tmp_path):            # UseCaseValidationError, message has the path
def test_loader_invalid_yaml(tmp_path):            # "name: [unclosed" -> UseCaseValidationError
def test_loader_non_mapping(tmp_path):             # "- a\n- b" -> UseCaseValidationError
def test_loader_reports_unknown_entity_with_path(tmp_path):
    # copy the real file, change one accepted_entities to "nope";
    # error message contains the file path and "unknown entity 'nope'"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/use_cases -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Write the YAML and implement `load_use_case`** (`yaml.safe_load` + `UseCase.model_validate`, wrapping `OSError`, `yaml.YAMLError` and `pydantic.ValidationError`).

- [ ] **Step 4: Run the tests plus checks**

Run: `uv run pytest tests/unit -q && uv run ruff check src tests && uv run mypy src`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add use_cases/reservation_management.yaml src/app/use_cases tests/unit/use_cases
git commit -m "feat(use-cases): add reservation ontology and validating loader"
```

---

### Task 6: Persistence + Alembic baseline

**Files:**

- Create: `src/app/persistence/__init__.py`, `src/app/persistence/db.py`, `alembic.ini`, `migrations/env.py`, `migrations/script.py.mako`, `migrations/versions/<rev>_baseline.py`
- Test: `tests/unit/persistence/test_db.py`, `tests/integration/test_database.py`

**Interfaces:**

- Consumes: `Settings.database_url` (Task 2).
- Produces:
  - `NAMING_CONVENTION: dict[str, str]`, the standard SQLAlchemy set: `ix_%(column_0_label)s`, `uq_%(table_name)s_%(column_0_name)s`, `ck_%(table_name)s_%(constraint_name)s`, `fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s`, `pk_%(table_name)s`.
  - `class Base(DeclarativeBase)` with `metadata = MetaData(naming_convention=NAMING_CONVENTION)`.
  - `create_db_engine(settings: Settings) -> Engine` with `pool_pre_ping=True` and `connect_args={"connect_timeout": 3}`.
  - `create_session_factory(engine: Engine) -> sessionmaker[Session]` with `expire_on_commit=False`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/persistence/test_db.py
def test_base_metadata_has_naming_convention():
    assert Base.metadata.naming_convention["pk"] == "pk_%(table_name)s"
def test_engine_uses_psycopg3():
    assert create_db_engine(Settings(_env_file=None)).dialect.driver == "psycopg"

# tests/integration/test_database.py   (pytestmark = pytest.mark.integration)
def test_can_connect():                 # engine.connect().execute(text("SELECT 1")).scalar() == 1
def test_alembic_upgrade_head():        # alembic.command.upgrade(Config("alembic.ini"), "head") raises nothing
```

- [ ] **Step 2: Run the unit tests to verify they fail**

Run: `uv run pytest tests/unit/persistence -q`
Expected: FAIL (ImportError).

- [ ] **Step 3: Implement `db.py`, then set up Alembic**

Run `uv run alembic init migrations`. In `alembic.ini`, leave `sqlalchemy.url` empty. In `migrations/env.py`: `target_metadata = Base.metadata`, and in online mode `connectable = create_db_engine(get_settings())`. Do not pass the URL through `config.set_main_option`, because `%` in a password breaks configparser. In offline mode, use `url=get_settings().database_url.render_as_string(hide_password=False)` directly in `context.configure`. Then `uv run alembic revision -m "baseline"` (empty upgrade/downgrade).

- [ ] **Step 4: Run unit and integration tests**

Run: `uv run pytest tests/unit -q`, then `docker compose up -d postgres && DATABASE_HOST=localhost uv run pytest -m integration tests/integration/test_database.py -q`
Expected: all pass. `uv run alembic current` shows the baseline revision as head.

- [ ] **Step 5: Commit**

```bash
git add src/app/persistence alembic.ini migrations tests/unit/persistence tests/integration
git commit -m "feat(persistence): add SQLAlchemy base, engine factory and Alembic baseline"
```

---

### Task 7: Readiness endpoint

**Files:**

- Create: `src/app/readiness.py`
- Modify: `src/app/routes.py`, `src/app/server.py`
- Test: `tests/unit/test_readiness.py`, `tests/unit/test_routes.py`, `tests/integration/test_ready.py`

**Interfaces:**

- Consumes: `create_db_engine` (Task 6), `get_settings` (Task 2).
- Produces:
  - `DependencyStatus(BaseModel, frozen): ok: bool, detail: str | None = None`
  - `ReadinessReport(BaseModel, frozen): status: Literal["ready", "not_ready"], dependencies: dict[str, DependencyStatus]`
  - `check_database(engine: Engine) -> DependencyStatus`: runs `SELECT 1` and catches `SQLAlchemyError` → `ok=False, detail=<exception class name>`. Never include the URL or password in `detail`.
  - `check_duckling(client: httpx.Client, base_url: str) -> DependencyStatus`: `GET {base_url}/`. Duckling's root answers `quack!`. A 200 status means ok. `httpx.HTTPError` → `ok=False`.
  - `class ReadinessService(engine: Engine, client: httpx.Client, duckling_url: str)` with `check() -> ReadinessReport` (keys `"database"`, `"duckling"`).
  - `get_readiness_service(request: Request) -> ReadinessService` reads it from `request.app.state.readiness`.
  - `create_app()` gets a lifespan that builds the engine, an `httpx.Client(timeout=settings.duckling_timeout_seconds)` and the `ReadinessService` on `app.state.readiness`. On shutdown it closes the client and disposes the engine. `/health` stays dependency-free.
  - Route `GET /ready` (sync `def`) → 200 with the report when `status == "ready"`, otherwise 503 with the same body.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_readiness.py
def test_check_database_ok():               # create_engine("sqlite://") -> ok=True
def test_check_database_fails_fast():
    # create_engine("postgresql+psycopg://u:secret@127.0.0.1:1/x", connect_args={"connect_timeout": 1})
    # -> ok=False, "secret" not in (detail or ""), completes in < 3 s
def test_check_duckling_ok():               # httpx.MockTransport returning 200 "quack!"
def test_check_duckling_down():             # MockTransport raising httpx.ConnectError -> ok=False
def test_check_duckling_server_error():     # 500 -> ok=False

# tests/unit/test_routes.py
# Use app.dependency_overrides[get_readiness_service] with a fake whose check() returns a fixed report.
# Build the TestClient without triggering the real lifespan: create_app() is used, and dependencies
# are overridden before requests are sent. The lifespan must not fail when Postgres/Duckling are
# down, because engine creation is lazy.
def test_health_ok():                        # 200 {"status": "ok"}
def test_ready_returns_200_when_all_ok():
def test_ready_returns_503_when_duckling_down():
    # body["status"] == "not_ready" and body["dependencies"]["duckling"]["ok"] is False

# tests/integration/test_ready.py (integration): with compose up, GET /ready via TestClient -> 200
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/unit/test_readiness.py tests/unit/test_routes.py -q`
Expected: FAIL (ImportError / 404 on `/ready`).

- [ ] **Step 3: Implement `readiness.py`, the route and the lifespan** per Interfaces.

- [ ] **Step 4: Run all tests plus checks**

Run: `uv run pytest -q && uv run ruff check src tests && uv run mypy src`, then `docker compose up -d && DATABASE_HOST=localhost DUCKLING_URL=http://localhost:8000 uv run pytest -m integration -q`
Expected: all pass. Manual check: `docker compose stop duckling && curl -s -o /dev/null -w '%{http_code}' localhost:3000/ready` prints `503`.

- [ ] **Step 5: Commit**

```bash
git add src/app/readiness.py src/app/routes.py src/app/server.py tests
git commit -m "feat(api): add /ready endpoint checking Postgres and Duckling"
```

---

### Task 8: README

**Files:**

- Modify: `README.md`

**Interfaces:**

- Consumes: everything above (commands, env vars, layout).

- [ ] **Step 1: Write `README.md`** with the 10 sections from design §5.1, in that order. Fixed content:
  - The example uses `"Book a table for 3 people tomorrow at 8 PM"` (EN) and `"Je voudrais réserver une table pour 4 personnes demain à 20h"` (FR), with a §8.2-shaped response labelled **"Target output (not implemented yet)"**.
  - The status checklist lists the 8 phases from `TECHNICAL_SPECS.md` §12. Phase 1 is checked, and the others are unchecked.
  - The configuration table lists exactly the variables in `.env.example`.
  - The layout shows the real tree (`src/app`, `src/settings`, `use_cases/`, `migrations/`, `tests/`, `docs/`).
  - Dev commands: `uv run pytest`, `uv run pytest -m integration` (needs `docker compose up -d`), `uv run ruff check src tests`, `uv run mypy src`, `uv run alembic revision -m "..."`, `uv run alembic upgrade head`.
  - The Apple Silicon note: FastText compiles from source and needs the Xcode Command Line Tools.
  - Datasets: per-language folders, the three value kinds, the required `reference_time`, and `ar/` out of scope.

- [ ] **Step 2: Verify the README against reality**

Run each Quickstart and Development command from a clean shell (`docker compose down -v` first).
Expected: every command succeeds as written. The env table matches `grep -E '^[A-Z_]+=' .env.example`. Every path in the layout section exists.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: rebuild README for Phase 1 foundation"
```
