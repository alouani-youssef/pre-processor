## Technical Specification

# **NLU Engine: Unified Technical Specification**

Architecture defined

MVP specification

Version 0.3.0

| Property                  | Decision                                                                                        |
| ------------------------- | ----------------------------------------------------------------------------------------------- |
| Project                   | Pre-Processor                                                                                   |
| Language                  | Python 3.12 (pinned `>=3.12,<3.13` for FastText)                                                |
| Database                  | PostgreSQL 17+                                                                                  |
| Architecture              | Modular monolith                                                                                |
| API                       | FastAPI                                                                                         |
| NLP approach              | Extractive: deterministic entity extraction + trained intent and slot models                    |
| Training                  | Domain-specific supervised training                                                             |
| Language processing       | Dedicated Language Server module                                                                |
| System entity extraction  | Duckling                                                                                        |
| Initial intent classifier | TF-IDF + Logistic Regression (per language) + `none` intent                                     |
| Slot extraction           | Trained span tagger: spaCy `spancat_singlelabel`, one per language                              |
| Language detection        | FastText `lid.176.ftz` (`fasttext-numpy2-wheel`)                                                |
| Languages                 | English, French                                                                                 |
| Deployment model          | One process serves every registered use case; one active version per use case, others on demand |
| Training execution        | Asynchronous (`202` + job record); evaluation queued after training on its own worker           |

## Changes in v0.3.0

This version aligns the specification with the implemented system (all roadmap phases delivered).

- **Slot tagger is a spaCy span categorizer** (§6.4), not a CRF: `spancat_singlelabel` over 1–16-token spans, with extractor placeholders and static word vectors as features. The intent is not a model input; spans are filtered to the intent's slots. `python-crfsuite` is no longer used.
- **The language is always detected** (§3.4). Requests cannot name a language; the v0.2 "caller's language first" rule is withdrawn.
- **Multi-use-case serving** (§3.5): every registered use case is served by one process; models are addressed as `<use_case>[:<version>]` (Docker-style, `latest` = active version).
- **Asynchronous training and evaluation** (§3.5, §7.4): `POST /v1/training` answers `202`; training runs on a background worker; each trained version is then evaluated asynchronously on a separate worker and its report is served by `GET /v1/metrics?model=`.
- **`ambiguous` slots have a `null` value** (§6.5), with both rivals in `rejected`.
- **Package and artifact layouts** (§7.4, §7.5), **database tables** (§9) and **source structure** (§11) now describe what exists.

## Changes in v0.2.0

This version records the architecture decided after Phase 1. [`ARCHITECTURE.md`](ARCHITECTURE.md) is the authoritative description of the layers, [`ROADMAP.md`](ROADMAP.md) replaces §12, and [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md) defines how data is annotated.

- **Slots are learned** (§6): a trained sequence tagger decides which part of a message fills which slot. Entity extractors supply clues and typed values. This replaces the v0.1 "deterministic slot mapping in MVP" rule.
- **Layered pipeline** (§2.3): language identification & preprocessing → entity recognition → entity normalization → intent classification → slot tagging → slot resolution & states.
- **Typed entities with constraints** (§4.6): each entity has a type that drives its extraction, span boundaries and normalization, plus entity-level constraints. Slots add per-intent business constraints.
- **New `rating` type** for values such as "4/5", "5 stars", "10/10".
- **Slot confidence and selection rule** (§6.5): the best candidate that satisfies the constraints and the confidence threshold is chosen; otherwise the value is `null`. Rejected candidates are reported.
- **`none` intent** for out-of-scope messages (§5).
- **Language policy** (§3.4): the caller's language, else FastText detection, else rejection; no guessing.
- **The engine stops at a structured result** (§1.3): no dialogue and no business execution.
- **Python 3.12** and `fasttext-numpy2-wheel` (no FastText build exists for newer Pythons).

# **1. Project vision and objectives**

## **1.1 Vision**

Build a reusable, trainable NLU engine inspired by the architectural concepts of Botpress V12.

The engine should transform natural-language input into structured, typed, validated information using a combination of:

- Language processing.
- Intent classification.
- Entity extraction.
- Semantic slot mapping.
- Business-rule validation.
- Domain-specific training.

The engine is not intended to be a universal conversational AI platform.

It is a reusable framework that can be configured and trained for one specific use case at a time.

Examples:

| Use case                | Example intent   | Example slots                        |
| ----------------------- | ---------------- | ------------------------------------ |
| Restaurant reservations | `book_table`     | `party_size`, `date`, `time`         |
| Job extraction          | `search_jobs`    | `seniority`, `location`, `work_mode` |
| Customer support        | `report_issue`   | `issue_type`, `product`, `severity`  |
| E-commerce              | `search_product` | `category`, `brand`, `price_range`   |

## **1.2 Primary objectives**

1. Deterministic and reproducible extraction wherever possible.
2. Trainable intent classification.
3. Extensible entity extraction.
4. Explicit domain ontology and slot definitions.
5. Versioned and reproducible training.
6. Independent evaluation of every component.
7. Language-specific processing.
8. Consistent inference contracts regardless of the underlying model.

## **1.3 Non-objectives for MVP**

- Generative AI or LLM-based extraction.
- Autonomous agents.
- Conversation orchestration.
- Conversation memory.
- Distributed processing infrastructure.
- Multi-service deployment.
- General-purpose semantic search.
- Vector databases.
- Automatic retraining from production predictions.
- Dialogue management (asking the user for missing slots) and business execution (creating, changing or cancelling bookings). The engine returns slot states; the calling system acts on them.

# **2. Global architecture**

## **2.1 Architecture overview**

The system consists of five principal layers:

**API Layer**

FastAPI · Request validation · Inference endpoints · Training endpoints

**NLU Runtime**

**Language Server**

Detection, normalization, tokenization, linguistic processing

**Entity Engine**

Duckling, dictionaries, patterns, optional NER

**Intent Engine**

Vectorization, classification, ranking

**Slot Engine**

Mapping, compatibility, validation

**Result Aggregator**

Unified structured response

**Training & Model Management**

Datasets · Annotation · Training · Evaluation · Packaging · Registry

**Persistence Layer**

PostgreSQL · Dataset metadata · Ontology · Training history · Model registry

Duckling is an external service integrated through HTTP. It is not part of the Python runtime itself.

## **2.2 Architectural principles**

| Principle                | Specification                                               |
| ------------------------ | ----------------------------------------------------------- |
| Modular monolith         | One deployable Python application                           |
| Separation of concerns   | Each engine owns its own responsibility                     |
| Domain independence      | Shared runtime, configurable domain intelligence            |
| Model independence       | Runtime does not depend on training implementation          |
| Deterministic extraction | Prefer rules for structured, well-defined entities          |
| Reproducibility          | Version datasets, configurations and model artifacts        |
| Explicit contracts       | Components communicate through typed schemas                |
| Observability            | Record confidence, processing time and extractor provenance |

## **2.3 Inference pipeline**

```
Incoming text + reference_time + timezone   (POST /v1/parse?model=<use_case>[:<version>])
     |
     v
0. Language identification & preprocessing
   language policy -> normalization (offset map) -> tokens -> word features
     |
     v
1. Entity recognition
   Duckling | patterns | dictionaries -> candidates -> overlap resolution
     |
     v
2. Entity normalization
   typed values per type, date/time parts, entity-level constraint checks
     |
     v
3. Intent classification (trained)          -> intent + candidates, or `none`
     |
     v
4. Slot tagging (trained sequence tagger)    -> slot spans with confidences
     |
     v
5. Slot resolution & states
   overlapping typed entity -> value; constraints; confidence rule; states
     |
     v
Structured response
```

Layers 0–2 are use-case independent and know nothing about intents or slots. Layers 3–5 use the selected use case's ontology and the trained models of the selected version. The orchestration is `app.inference.engine.InferenceEngine.parse`; see [`ARCHITECTURE.md`](ARCHITECTURE.md) §2 for each layer's implementation.

If layer 0 does not return `detected`, or the version has no models for the detected language, the response is `200` with `language` set and empty intent, entities, slots and labels.

# **3. Language Server specification**

## **3.1 Responsibility**

The Language Server provides reusable language-processing capabilities independently of the active use case.

It must not contain restaurant-specific, job-specific or customer-support-specific logic.

## **3.2 Modules**

| Module        | Implementation                            | Responsibilities                                                                                                       |
| ------------- | ----------------------------------------- | ---------------------------------------------------------------------------------------------------------------------- |
| Detection     | `app.language.detection.FastTextDetector` | Masked FastText prediction, relative confidence, `detected` / `unsupported` / `uncertain`                              |
| Normalization | `app.language.processing.normalization`   | NFC per grapheme cluster, straight quotes, whitespace and `!`/`?` collapsing, lowercase copy, per-character offset map |
| Tokenization  | `app.language.processing.tokenization`    | spaCy tokens with original and normalized offsets and word features                                                    |
| Capabilities  | `app.language.capabilities`               | Which language supports detection, normalization, tokenization                                                         |
| Model loading | `app.language_services`                   | Loads FastText and the spaCy models at startup; failures are reported by `/ready`, never fatal                         |

Sentence segmentation, lemmatization and stemming are not used by any layer and are not implemented. TF-IDF vectorization belongs to the intent classifier (`app.classification.model`).

## **3.3 Implementation structure**

```
language/
├── capabilities.py          capability registry (en, fr)
├── detection/
│   └── fasttext_detector.py FastTextDetector, mask_for_detection
└── processing/
    ├── normalization.py     normalize() → NormalizedText (text, lowered, spans)
    ├── tokenization.py      spaCy tokens → Token contracts
    └── processor.py         LanguageProcessor: normalize + tokenize for one language
```

## **3.4 Initial implementation decisions**

- FastText `lid.176.ftz` for language detection, via `fasttext-numpy2-wheel` (Python 3.12).
- spaCy for tokenization and linguistic processing (`en`, `fr`). The medium models (`en_core_web_md`, `fr_core_news_md`) also provide the tokenizer and the 300-dim static word vectors used by the slot tagger.
- Scikit-learn for TF-IDF.
- SentencePiece as a future extension.
- NLTK is optional, not a required dependency.

**Language policy** (the language is always detected; requests cannot name one):

1. Drop whitespace tokens that contain a digit or `@` (references, phones, emails carry no language signal). An empty result is `uncertain`.
2. Predict the top `k` FastText labels.
3. Top raw score below `LANGUAGE_FLOOR` (default 0.30) → `uncertain`.
4. Top label not a supported language → `unsupported`.
5. Confidence = top score ÷ summed scores of the supported languages among the candidates. Below `LANGUAGE_THRESHOLD` (default 0.80) → `uncertain`; otherwise `detected`.

Never fall back to a guessed language: `unsupported` and `uncertain` are `200` answers.

Language support must be capability-based. Detecting Arabic does not mean that the engine automatically supports Arabic lemmatization, Darija tokenization or Arabic intent classification.

## **3.5 API contracts**

| Endpoint                                                   | Method | Responsibility                                                              |
| ---------------------------------------------------------- | ------ | --------------------------------------------------------------------------- |
| `/v1/detect`                                               | POST   | Detect language                                                             |
| `/v1/normalize`                                            | POST   | Normalize input                                                             |
| `/v1/tokenize`                                             | POST   | Return tokens and offsets                                                   |
| `/v1/process`                                              | POST   | Execute language pipeline                                                   |
| `/v1/languages`                                            | GET    | List supported languages                                                    |
| `/v1/parse?model=<use_case>[:<version>]`                   | POST   | Run full NLU inference for one model                                        |
| `/v1/models`                                               | GET    | List servable models as `<use_case>:<version>` with `active`/`loaded` flags |
| `/v1/metrics?model=<use_case>[:<version>]`                 | GET    | Evaluation and training metrics of a model version                          |
| `/v1/evaluate?model=<use_case>[:<version>]&calibrate=true` | POST   | Evaluate a model version now (synchronous)                                  |
| `/v1/use-cases`                                            | GET    | Use cases available for training (datasets, trainable languages, models)    |
| `/v1/use-cases/{name}`                                     | GET    | Ontology, revision and datasets of one use case (Studio)                    |
| `/v1/use-cases/{name}/datasets/{lang}/{split}`             | GET    | One page of a dataset, filtered, with facets and issues (Studio)            |
| `/v1/use-cases/{name}/versions`                            | GET    | Versions of a use case with job, artifact and serving state (Studio)        |
| `/v1/models/{model}/training`                              | GET    | Training record of a model version (Studio)                                 |
| `/v1/training`                                             | POST   | Queue training of a use case; `202` with the model reference                |
| `/v1/training/{model}`                                     | GET    | Training job and evaluation status for `<use_case>:<version>`               |
| `/health`                                                  | GET    | Liveness                                                                    |
| `/ready`                                                   | GET    | Postgres, Duckling and model-loading status; `503` if any failed            |

Every route is documented in the OpenAPI schema (`/docs`, `/openapi.json`) with a tag (`health`, `language`, `inference`, `models`, `training`, `evaluation`), a summary, and its error responses. Errors raised by the API have the body `{"detail": "<message>"}`.

`GET /v1/use-cases` lists every registered use case with `ontology_version`, `languages`,
per-language `datasets` (`{"train": bool, "eval": bool}`), `trainable_languages` (both splits
present) and `models` (servable `<use_case>:<version>` references, newest first). Folders that
fail to load appear with `valid: false` and `error`, and `error_message` (optional; the
human-readable load message, where `error` is the error kind) on `UseCaseInfo`.

**Studio endpoints** (read-only, used by the UI):

- `GET /v1/use-cases/{name}` returns `{name, ontology_version, revision, ontology, datasets}`. `404` for an unknown use case.
- `GET /v1/use-cases/{name}/datasets/{lang}/{split}` returns one page of a dataset file. Query params, all optional and combined with AND: `offset` (≥ 0, default 0), `limit` (1–200, default 50), `q` (case-insensitive substring of `text` or `id`), `intent`, `entity` (has a valid span of that type), `role` (has a valid span with that role), `label` (has a label of that type), `issues` (`any` \| `error` \| `warning`). The response is `{use_case, language, split, header, examples, total, total_all, offset, limit, facets, issue_totals, file_issues, revision}`:
  - `examples` is the requested page in file order. Each example is `{id, text, intent, spans, labels, issues}`; a span is `{type, value, start, end, normalized, role, invalid}`, a label `{type, value, normalized}` and an issue `{severity, code, example_id, message}`. An issue is attached to every example whose `id` equals its `example_id`.
  - `total` counts the examples matching the filters; `total_all` the examples in the file.
  - `facets` = `{intents, entities, roles, labels, issues}` maps each value to a count of examples, computed over every filter except the facet's own dimension. Spans flagged `invalid` never count. `facets.issues` always has `any`, `error` and `warning`.
  - `issue_totals` = `{error, warning}` counts the issues in the whole file; `file_issues` lists those whose `example_id` is empty or matches no example in the file. Both are independent of the page.

  The parsed file is cached in process (LRU of 16), keyed by the dataset path, `mtime_ns` and size plus those of `def.yaml`, so editing either invalidates it. `404` for an unknown use case, an undeclared language or a missing file; `422` for unparseable YAML, non-UTF-8 content, a file without a `dataset` mapping, or invalid query params. Validation issues never fail the call.
- `GET /v1/use-cases/{name}/versions` returns `{use_case, versions}` built from job records and artifact folders, numeric version newest first. Each version is `{model, version, status, error, submitted_at, started_at, finished_at, evaluation, has_artifacts, has_training_record, has_evaluation, active, loaded}`; `active` and `loaded` are `null` when there is no model store. It never returns `503`.
- `GET /v1/models/{model}/training` returns the version's `training.json`. `404` when the reference has no explicit version or the file is missing.

`revision` is a checksum of the underlying file, reserved for conditional writes.

`POST /v1/training` accepts a registered use case and optional language subset and version:

```json
{
  "use_case": "reservation_management",
  "language": "all",
  "version": "20261202T134501123456Z"
}
```

`language` defaults to `all`; `version` is optional, generated when omitted, and may not be
`latest`. Training is asynchronous. The request is validated synchronously: missing use cases or
datasets return `404`, invalid ontology, datasets, language or version return `422`, and a
version already bound to different inputs (trained or queued) returns `409`. Otherwise it answers
`202`:

```json
{
  "accepted": true,
  "model": "reservation_management:20261202T134501123456Z",
  "status": "queued",
  "reused": false,
  "status_url": "/v1/training/reservation_management:20261202T134501123456Z"
}
```

The use-case definition and selected `train.yaml` files are fingerprinted. When a trained
version or an in-flight job already has that fingerprint, no job is created: the response
returns that model with `reused: true` and its current status. Eval data alone never creates a
version.

`GET /v1/training/{model}` returns the job record: `status` (`queued`, `training`,
`succeeded`, `failed`), `languages`, `training_fingerprint`, `submitted_at`, `started_at`,
`finished_at`, `error`, and `evaluation` (`status`: `pending`, `running`, `succeeded`, `failed`,
`skipped`; `error`, `started_at`, `finished_at`). One background worker per process runs training;
the artifacts file lock still serializes training across processes. When training succeeds the
job is `succeeded`, the running server rescans that use case (served without a restart), and the
version's evaluation is triggered asynchronously on a separate worker: each trained language's
`eval.yaml` with calibration, written to `<version>/evaluation.json`. Evaluation failure does not
fail the job. Records live in `ARTIFACTS_DIR/.jobs/<use_case>/<version>.json`; at startup,
training left active by a stopped process is marked `failed` (`interrupted`) and unfinished
evaluations are queued again. Versions
trained without a job (CLI, earlier releases) report `succeeded`. Unknown references return
`404`; a reference without a version returns `422`.

`GET /v1/metrics?model=<use_case>[:<version>]` (bare name or `latest` = active version) returns `{"model", "evaluation",
"evaluated_at", "training"}`: the end-to-end evaluation report (`null` until evaluated) and the
per-language classifier and slot metrics written at training time (`{"classifiers": {lang: …}, "slots": {lang: …}}`). `model` is the resolved reference. Unknown models return `404`; a missing or malformed `model` returns `422`. For an explicit `<use_case>:<version>` the report is read from disk when there is no model store or the version is not served; a bare name without a model store still returns `503`.
Design: `docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md`.

`POST /v1/evaluate?model=<use_case>[:<version>]&calibrate=true` evaluates one model version. A bare name or `latest` uses the active served version, then the `MODEL_VERSIONS` pin, then the latest complete artifact version; `calibrate` defaults to `true`. The use-case name must resolve to a direct child of the configured `USE_CASES_DIR` (default `uses_cases`). The endpoint reads `def.yaml` and each configured language's `eval.yaml`, then evaluates with `ARTIFACTS_DIR` and the configured Duckling service. It runs synchronously, returns the same report shape as `python -m app.evaluation`, and does not write `evaluation.json` (only the post-training evaluation does). Missing use cases, ontology files, datasets, or model versions return `404`; a malformed reference or invalid ontology YAML returns `422`.

**Use case identity.** A use case is `USE_CASES_DIR/<name>/def.yaml` whose `name:` equals `<name>`. Folders that disagree are not served and are reported by `/ready` as `inference:<name>`.

**Multi-use-case inference.** `POST /v1/parse?model=<use_case>[:<version>]` selects the model with one required query parameter: the model name is the use case name, and the optional `:<version>` suffix pins a version (e.g. `reservation_management:v1.0.0`). References are normalized like Docker tags: a bare name becomes `<use_case>:latest`, and `latest` resolves to the active version. `latest` is reserved and cannot be used as a trained version (`POST /v1/training` returns `422`). The parse response `metadata.model` is the resolved reference. A missing or malformed reference (`:v1`, `name:`, `a:b:c`) returns `422`. The body is the parse request (`text`, `reference_time`, `timezone`, `options`). The language is always detected (layer 0) and cannot be supplied; without a working language detector `/v1/parse` returns `503`. Models are keyed by `(use_case, version)`. Each use case's active version is resolved as: `MODEL_VERSIONS` pin → active registry deployment → newest package → artifact version covering the most languages (newest first). Active versions load at startup and are never evicted; other versions load on first request and at most `MAX_LOADED_VERSIONS` of them stay in memory (LRU). Unknown use case or version: `404`; use case without a servable model, or a model that fails to load: `503`. The response `metadata` carries `use_case` and `model_version`.

`GET /v1/models` returns `{"models": [{"model": "<use_case>:<version>", "use_case", "version", "active", "loaded"}]}`, one entry per servable model, the active one first within each use case and then newest version first. Use cases with no trained model have no entries. It does not list evaluation runs or training jobs. `/ready` reports `inference` ok when at least one use case is served. Design: `docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md`.

**Critical requirement:** Always preserve original input and source offsets. If normalization changes character positions, maintain an explicit mapping between normalized and original text.

# **4. Entity extraction specification**

## **4.1 Responsibility**

The Entity Engine identifies meaningful entities in input text.

It must support multiple independent extractors and aggregate their results into a unified entity representation.

## **4.2 Extractor types**

| Extractor           | Entity types                                  | Technology                                       |
| ------------------- | --------------------------------------------- | ------------------------------------------------ |
| System entities     | `number`, `time` (split into `date` / `time`) | Duckling                                         |
| Pattern entities    | `reference`, `email`, `phone`, `rating`       | Regex (+ `phonenumbers`)                         |
| Dictionary entities | `status` and other closed lists               | Custom + RapidFuzz                               |
| Free spans          | `person`, `text`                              | None: found only by the trained slot tagger (§6) |

Statistical NER is not a separate extractor. Names are learned as slots by the slot tagger.

## **4.3 Duckling integration**

Duckling should run as a separate HTTP service.

The Python adapter is responsible for:

- HTTP communication.
- Dimension selection.
- Locale selection.
- Reference-time handling.
- Response normalization.
- Error handling.
- Timeouts and health checks.

The adapter must not assume every Duckling dimension is supported in every locale.

Example:

```
{
  "text": "Book a table for 3 people tomorrow at 8 PM",
  "locale": "en_US",
  "dimensions": ["number", "time"],
  "reference_time": "2026-11-30T08:00:00Z"
}
```

## **4.4 Unified entity contract**

```
{
  "type": "number",
  "raw": "3",
  "value": 3,
  "start": 18,
  "end": 19,
  "extractor": "duckling",
  "confidence": null,
  "metadata": {}
}
```

Confidence must be nullable. A deterministic extractor does not necessarily provide a calibrated probability.

## **4.5 Aggregation rules**

The aggregator must:

1. Collect candidates from every extractor.
2. Normalize their output.
3. Preserve original source offsets.
4. Identify duplicate entities.
5. Resolve conflicting overlaps using configurable precedence.
6. Preserve competing candidates when the result is ambiguous.
7. Return extractor provenance.

Never silently discard a candidate just because another extractor found an overlapping span.

## **4.6 Entity types, normalization and constraints**

Every ontology entity declares a **type**. The type decides which extractor supplies candidates, what an annotated span covers ([`docs/annotation-guidelines.md`](docs/annotation-guidelines.md)), how the value is normalized, and which constraint keys are allowed.

| Type        | Normalized value                  | Constraint keys                             |
| ----------- | --------------------------------- | ------------------------------------------- |
| `number`    | integer (decimal where allowed)   | `min`, `max`, `integer`                     |
| `date`      | `YYYY-MM-DD`                      | `not_before`, `not_after`, `max_days_ahead` |
| `time`      | `HH:MM` 24h (range: `{from, to}`) | `between`, `step_minutes`                   |
| `phone`     | E.164                             | `default_region`, `allowed_regions`         |
| `email`     | lowercase                         | none                                        |
| `reference` | uppercase                         | `pattern`                                   |
| `status`    | canonical value                   | values from `allowed_values`                |
| `rating`    | `{value, scale}`                  | `scales`                                    |
| `person`    | exact text                        | `min_tokens`, `max_tokens`, `max_length`    |
| `text`      | exact text                        | `min_length`, `max_length`                  |

- **Entity-level constraints** state what an entity can ever be. A candidate that breaks one is never selected for a slot.
- **Slot-level constraints** (per intent, §6.2) state business rules and may only tighten entity-level ones.
- Relative date constraints refer to `reference_date`, never to the server clock.
- Unknown constraint keys for a type are a configuration error.

# **5. Intent engine specification**

## **5.1 Responsibility**

The Intent Engine predicts which defined operation or action best matches the input.

Intent classification must be trainable for each use case.

## **5.2 Initial algorithm**

Start with:

- TF-IDF vectorization.
- Word n-grams.
- Character n-grams.
- Logistic Regression.
- Probability or score-based ranking.
- Unknown-intent threshold.

Why this combination?

It is lightweight, interpretable, reproducible and an excellent baseline for relatively structured language.

**Implemented configuration** (`app.classification.model`):

| Part               | Setting                                                                                                             |
| ------------------ | ------------------------------------------------------------------------------------------------------------------- |
| Input              | `normalize(text).lowered`, every digit run replaced by `0` (not for `feedback_rating`, whose label _is_ the digits) |
| Word features      | `TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True)`                                                            |
| Character features | `TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), sublinear_tf=True)`                                        |
| Classifier         | `LogisticRegression(C=10, class_weight="balanced", max_iter=2000, random_state=0)`                                  |
| Decision           | top 5 candidates; intent `null` if the best is `none` or scores below `thresholds.intent`                           |
| Artifacts          | `classifiers/<lang>/intent.joblib`, `policy_topic.joblib`, `feedback_rating.joblib`, `metrics.json`                 |

`C=10` instead of the default `C=1`: with 11 classes the default spread probability so thinly (median top probability 0.41) that a 0.5 threshold rejected 67% of in-scope messages.

## **5.3 Training contract**

Input:

```
{
  "text": "I want to reserve a table",
  "intent": "book_table"
}
```

Output:

```
{
  "intent": "book_table",
  "confidence": 0.94,
  "candidates": [
    {
      "name": "book_table",
      "confidence": 0.94
    },
    {
      "name": "modify_reservation",
      "confidence": 0.04
    }
  ]
}
```

These scores are illustrative. They must not be treated as calibrated probabilities until calibration has been evaluated.

## **5.4 Classification requirements**

- Multiple intent candidates.
- Unknown-intent handling through a trained `none` intent (out-of-scope examples) plus a score threshold.
- Message-level labels that are not spans (e.g. `policy_topic`) use separate text classifiers trained the same way.
- Per-language training and evaluation.
- Class imbalance checks.
- Confidence threshold configuration.
- Immutable model versions.
- Reproducible vectorizer and classifier artifacts.

FastText can be evaluated as an alternative against the same dataset and metrics. Do not introduce it as a second mandatory classifier before establishing the baseline.

# **6. Slot engine specification**

## **6.1 Responsibility**

The Slot Engine decides which part of the message fills which slot of the predicted intent, and with what value, confidence and state.

**Entity extraction identifies what appears in the text. Slot tagging decides what it means for the selected intent.** Slot tagging is **learned from annotated examples**, as in Botpress V12. Duckling does not know that `3` means `party_size`. The trained tagger learns it from the examples, using the extracted entities as clues.

## **6.2 Slot definition**

Each slot belongs to an intent and declares:

- Name.
- Accepted entities (and therefore types).
- Required/optional.
- Accepted roles (`previous`, `new`) for change requests.
- Slot-level (business) constraints.
- Default value, if explicitly configured.

## **6.3 Slot states**

```
EMPTY
FILLED
MISSING
AMBIGUOUS
INVALID
NEEDS_CONFIRMATION
```

## **6.4 Slot tagging (trained)**

- One **spaCy `spancat_singlelabel` pipeline per language** (`app.slots.tagger.SlotTagger`), built on the tokenizer and 300-dim static vectors of `en_core_web_md` / `fr_core_news_md`. Decided with the owner over a CRF (design: `docs/superpowers/specs/2026-11-30-slot-tagger-design.md`).
- **Labels:** every slot name annotated as a span, including role slots such as `previous_value` / `new_value`. One label per span, spans never overlap.
- **Candidate spans:** every 1–16-token n-gram (`spacy.ngram_suggester.v1`).
- **Model:** `Tok2Vec.v2` = `MultiHashEmbed.v2` (width 96; `NORM`, `PREFIX`, `SUFFIX`, `SHAPE` + static vectors) → `MaxoutWindowEncoder.v2` (width 96, window 1, depth 4); `mean_max_reducer` (hidden 128); `Softmax.v2` scorer.
- **Extractor clues:** tokens inside an extracted entity get the placeholder `NORM` `__<type>__` (`__time__`, `__reference__`, …), so values of one type look alike to the model while shape and vectors come from the words.
- **The intent is not an input.** After tagging, only spans whose label is a slot of the predicted intent are kept.
- **Confidence:** the span's spancat score, clipped to `[0, 1]`.
- **Training:** seed 0, dropout 0.2, batches of 16, up to 40 epochs; early stopping on exact-span F1 of a dev split carved from training and grouped by base sentence (no stop before epoch 15, then after 8 stale epochs); the best epoch is kept. Training extracts entities with the runtime two-pass pipeline, so it needs Duckling.
- **Artifacts:** `slots/<lang>/model/` (a spaCy pipeline directory) and `slots/<lang>/metrics.json`.

## **6.5 Slot resolution, selection and states**

1. A tagged span takes the normalized value of the overlapping entity of a compatible type. `text` and `person` slots take the exact span text.
2. **Selection rule:** the value is the highest-confidence candidate that satisfies the entity constraints and is at or above the slot confidence threshold. If none qualifies, the value is `null`.
3. States:
   - `filled`: a candidate qualifies
   - `needs_confirmation`: it qualifies but breaks a slot-level business constraint
   - `invalid`: every candidate breaks an entity constraint
   - `missing` (required) or `empty` (optional): no candidate (`reason: "not mentioned"`) or none at or above the threshold (`reason: "below threshold (best …)"`)
   - `ambiguous`: another qualifying candidate with a **different value** scores within `0.10` of the best (`AMBIGUITY_MARGIN`); the value is `null` and both are listed in `rejected`
4. Every slot reports `confidence`, a `reason` when not `filled`, and its `rejected` candidates. Nothing is silently discarded.

# **7. Training and model management**

This is a core component, not an afterthought.

## **7.1 Training lifecycle**

```
Use Case Definition
       |
       v
Ontology Definition
       |
       v
Dataset Preparation
       |
       v
Annotation Validation
       |
       v
Dataset Splitting
       |
       v
Model Training
       |
       v
Model Evaluation
       |
       v
Threshold Calibration
       |
       v
Model Packaging
       |
       v
Model Registry
       |
       v
Deployment
```

## **7.2 Use-case configuration**

Each use case defines:

- Name and description.
- Supported languages.
- Intent definitions.
- Entity definitions.
- Slot schemas.
- Mapping rules.
- Validation rules.
- Extraction configuration.
- Model configuration.

Example:

```
name: restaurant_reservations
version: 1

languages:
  - en
  - fr

intents:
  - name: book_table
  - name: cancel_reservation
  - name: modify_reservation

entities:
  - name: party_size
    type: number

  - name: date
    type: date

  - name: time
    type: time

slots:
  book_table:
    - name: party_size
      required: true
      accepted_entities:
        - number

    - name: date
      required: true
      accepted_entities:
        - time

    - name: time
      required: true
      accepted_entities:
        - time
```

The configuration is illustrative. In the actual implementation, distinguish date and time entity types explicitly, rather than relying on a broad `time` label for both.

## **7.3 Dataset structure**

```
{
  "text": "I want to book a table for two tomorrow",
  "intent": "book_table",
  "entities": [
    {
      "type": "party_size",
      "start": 30,
      "end": 33,
      "value": 2
    },
    {
      "type": "date",
      "start": 34,
      "end": 42,
      "value": "tomorrow"
    }
  ]
}
```

Requirements:

- Each dataset references a versioned entity schema.
- Every entity and label definition includes a description and value type.
- Enum definitions declare canonical allowed values, validate membership after
  normalization, reject unknown values, and record the canonical value in
  `normalized`.
- Immutable dataset versions.
- Annotation validation.
- Duplicate detection.
- Train/validation/test splits.
- Class distribution checks.
- Annotation provenance.
- Exact character-offset validation.
- Human review for synthetic training examples.

## **7.4 Training responsibilities**

| Component                       | Training required?                            |
| ------------------------------- | --------------------------------------------- |
| Intent classifier (+ `none`)    | Yes                                           |
| Label classifiers               | Yes                                           |
| Slot tagger                     | Yes                                           |
| Static word vectors             | No (pretrained, from the spaCy medium models) |
| Duckling                        | No                                            |
| Dictionary extractor            | No                                            |
| Pattern extractor               | No                                            |
| Slot resolution and constraints | No (configuration)                            |
| Language detection              | Pretrained model                              |

Training artifacts are stored separately from immutable packages:

```
ARTIFACTS_DIR/
├── .training.lock                         serializes training across processes
├── .jobs/<use_case>/<version>.json        job records (atomic writes)
└── <use_case>/<version>/
    ├── training.json                      model_version, use_case, ontology_version, languages,
    │                                      training_fingerprint, input_checksums, created_at
    ├── evaluation.json                    {model, evaluated_at, report} (async evaluation)
    ├── classifiers/<lang>/{intent,policy_topic,feedback_rating}.joblib, metrics.json
    └── slots/<lang>/model/, metrics.json
```

The REST training endpoint (`app.training.service.execute_training`) trains classifiers, then slots, into a staging directory under `ARTIFACTS_DIR`, writes `training.json`, and renames the staged version into place: a version directory is either complete or absent. The training fingerprint is the SHA-256 of `def.yaml` plus the selected `train.yaml` files; eval files are excluded. The package builder reads the exact artifact version named by its `--version` argument. A version is servable for the languages `training.json` declares that have both `intent.joblib` and `slots/<lang>/model/`; a version trained for a subset of languages serves only those (see §3.5 for active-version resolution).

## **7.5 Model package**

`python -m app.packaging build --version <v>` (`app.packaging.build_package`) assembles `PACKAGES_DIR/<use_case>/<version>/`:

```
<use_case>/<version>/
├── manifest.json            version, use_case, ontology_version, languages, created_at,
│                            files: {relative path: {sha256, size_bytes}}
├── ontology.json            the UseCase snapshot
├── preprocessing.json       languages, language threshold
├── extraction-rules.json    overlap precedence, blanked types, entity definitions
├── metadata.json            version, use case, ontology version, thresholds
│                            (calibrated `recommended_thresholds` when an evaluation is given)
├── evaluation.json
├── intent-model/<lang>/{intent,policy_topic,feedback_rating}.joblib
└── slot-model/<lang>/model/
```

- Building refuses an existing package directory and removes a partial one on failure: packages are immutable.
- `verify` (and every load by the inference server) recomputes each file's SHA-256 against the manifest.
- A package is served in preference to artifacts of the same version, and its `metadata.json` thresholds override the ontology's.
- Model binaries stay on the filesystem; PostgreSQL stores versions, checksums and deployment references (§9).

# **8. Unified inference contract**

## **8.1 Request**

`POST /v1/parse?model=<use_case>[:<version>]`. `reference_time` must carry a UTC offset; `timezone` is an IANA name; `text` is 1–10,000 characters and not blank. There is no `language` field: the language is always detected.

```
{
  "text": "Book a table for 3 people tomorrow at 8 PM",
  "reference_time": "2026-11-30T08:00:00Z",
  "timezone": "Africa/Casablanca",
  "options": {
    "include_entities": true,
    "include_slots": true,
    "include_intents": true
  }
}
```

## **8.2 Response**

```
{
  "text": "Book a table for 3 people tomorrow at 8 PM",
  "language": {
    "code": "en",
    "confidence": 0.99
  },
  "intent": {
    "name": "book_table",
    "confidence": 0.96
  },
  "intents": [
    {
      "name": "book_table",
      "confidence": 0.96
    }
  ],
  "entities": [],
  "slots": {
    "party_size": {
      "value": 3,
      "type": "number",
      "required": true,
      "status": "filled",
      "source": "entity",
      "confidence": 0.91,
      "reason": null,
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

- `intents` holds the top 5 candidates (including `none`); `intent` is `null` when the best is `none` or under the threshold.
- `entities` are the resolved layer 1–2 candidates; their `metadata` carries provenance (`duckling_dim`, the raw Duckling value, `part`, `grain`) and `fits` (per entity name, the constraint violations).
- `slots` has one entry per slot of the predicted intent; `labels` holds message labels (`policy_topic`, `feedback_rating`, `modification_field`).
- `metadata.model` is the resolved reference (never `latest`).
- `options.include_*: false` empties the corresponding fields.

This is the public contract. Internal engine outputs should have their own typed schemas and must not be coupled directly to HTTP response serialization.

# **9. Database specification**

## **9.1 Core tables**

Implemented (Alembic revisions `97c5a63859ca` baseline, `3b1f2a9c4d10` dataset versions, `7a8b9c0d1e2f` model registry):

| Table              | Responsibility                              | Key columns                                                                                                                      |
| ------------------ | ------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| `datasets`         | Dataset identity                            | `name`, `language`, `split` (unique together)                                                                                    |
| `dataset_versions` | Immutable dataset versions (insert-only)    | `dataset_id`, `version`, `checksum` (SHA-256), `example_count`, `entity_schema_version`, `report` (JSONB)                        |
| `model_versions`   | Registered model packages                   | `use_case`, `version` (unique together), `ontology_version`, `package_path`, `checksum`, `metadata_json`, `evaluation_json`      |
| `model_artifacts`  | Per-file checksums of a package             | `model_version_id`, `relative_path`, `checksum`, `size_bytes`                                                                    |
| `deployments`      | Active package per use case and environment | `use_case`, `environment`, `model_version_id`, `previous_deployment_id` (rollback chain), `active`, `deployed_by`, `deployed_at` |

Not implemented, by design for now: the ontology lives in `uses_cases/<name>/def.yaml` (not in `use_cases` / `intents` / `entities` / `slots` tables), training examples stay in the dataset YAML files, and training jobs and evaluation reports are JSON files under `ARTIFACTS_DIR` (§7.4). Postgres is optional at runtime: the server starts without it and only the registry deployment lookup and dataset/registry CLIs need it.

## **9.2 Database rules**

- PostgreSQL is the source of truth for dataset versions, the model registry and deployments. Use-case configuration is versioned in the repository (`def.yaml`).
- Use relational columns for frequently queried attributes.
- Use JSONB for flexible configuration and metadata.
- Use foreign keys for ontology and dataset relationships.
- Use immutable dataset and model version records.
- Keep binaries out of PostgreSQL.
- Track model artifact checksums.
- Keep training history separate from model deployment state.

## **9.3 Model deployment**

A deployment must reference one immutable model package.

It should also reference the exact ontology and preprocessing configuration used by that package.

A deployment must be reversible to a previous published version.

# **10. Selected dependencies**

This is the agreed initial stack, separated by responsibility.

| Category          | Dependency            | Purpose                                                                           |
| ----------------- | --------------------- | --------------------------------------------------------------------------------- |
| Runtime           | Python 3.12+          | Application runtime                                                               |
| API               | FastAPI               | HTTP API                                                                          |
| API               | Uvicorn               | ASGI server                                                                       |
| Contracts         | Pydantic              | Data validation                                                                   |
| Configuration     | pydantic-settings     | Environment configuration                                                         |
| Database          | PostgreSQL 17+        | Persistent storage                                                                |
| ORM               | SQLAlchemy 2.x        | Database access                                                                   |
| Driver            | psycopg 3             | PostgreSQL driver                                                                 |
| Migrations        | Alembic               | Schema migrations                                                                 |
| HTTP              | httpx                 | Duckling communication                                                            |
| Language          | fasttext-numpy2-wheel | FastText language detection (Python 3.12)                                         |
| Language          | spaCy                 | Linguistic processing                                                             |
| ML                | scikit-learn          | TF-IDF and classifiers                                                            |
| Numerical         | NumPy                 | Numerical operations                                                              |
| Numerical         | SciPy                 | Sparse matrices and scientific operations                                         |
| Serialization     | joblib                | Model serialization                                                               |
| Matching          | RapidFuzz             | Fuzzy dictionary matching                                                         |
| ML                | spaCy (`spancat`)     | Slot span tagger (`en_core_web_md`, `fr_core_news_md` 3.8.0, pinned in `uv.lock`) |
| ML                | python-crfsuite       | Declared but unused since the spancat decision; can be removed                    |
| Validation        | phonenumbers          | Phone parsing and E.164 normalization                                             |
| Configuration     | PyYAML                | Use-case and dataset files                                                        |
| Testing           | pytest                | Test framework                                                                    |
| Testing           | pytest-cov            | Coverage                                                                          |
| Quality           | Ruff                  | Linting and formatting                                                            |
| Typing            | mypy                  | Static type checking                                                              |
| Environment       | uv                    | Dependency management                                                             |
| Entity extraction | Duckling              | System entity extraction                                                          |
| Future            | SentencePiece         | Subword tokenization                                                              |

### **Initial installation**

```
uv init nlu-engine
cd nlu-engine

uv python pin 3.12

uv add \
  fastapi \
  "uvicorn[standard]" \
  pydantic \
  pydantic-settings \
  sqlalchemy \
  "psycopg[binary]" \
  alembic \
  httpx \
  fasttext-wheel \
  spacy \
  scikit-learn \
  numpy \
  scipy \
  joblib \
  rapidfuzz

uv add --dev \
  pytest \
  pytest-cov \
  ruff \
  mypy
```

Commit `uv.lock` to source control.

Do not add Redis, Kafka, Celery, Kubernetes or a vector database to the MVP. None solves a problem we have established needs solving yet.

# **11. Source-code structure**

The implemented structure (a module exists only when something uses it):

```
pre-processor/
├── pyproject.toml, uv.lock, alembic.ini, Dockerfile, docker-compose.yaml
├── src/
│   ├── app/
│   │   ├── app.py               entry point (`uv run start`)
│   │   ├── server.py            FastAPI factory, OpenAPI metadata, lifespan
│   │   ├── routes.py            /health, /ready
│   │   ├── readiness.py         dependency checks with a deadline
│   │   ├── language_services.py loads FastText + spaCy
│   │   ├── artifacts.py         artifact paths, fingerprints, manifests, metrics
│   │   ├── api/                 v1.py, training.py (routers), schemas.py, docs.py (OpenAPI)
│   │   ├── core/                contracts/ (Pydantic), interfaces.py (Protocols), exceptions.py
│   │   ├── language/            detection/, processing/, capabilities.py
│   │   ├── extraction/          duckling/, patterns/, dictionary/, candidates.py,
│   │   │                        aggregation.py, constraints.py
│   │   ├── classification/      model.py, intent.py, rating.py, training.py (CLI)
│   │   ├── slots/               tagger.py, resolution.py, training.py (CLI)
│   │   ├── evaluation/          end_to_end.py, calibration.py, entities.py (CLIs)
│   │   ├── inference/           engine.py, reference.py, store.py
│   │   ├── training/            service.py (plan + execute), jobs.py (async workers)
│   │   ├── packaging/           package.py (build, verify; CLI)
│   │   ├── registry/            service.py (register, publish, rollback; CLI)
│   │   ├── datasets/            validation.py, report.py, registry.py (CLI)
│   │   ├── use_cases/           loader.py, catalog.py
│   │   └── persistence/         db.py, models.py
│   └── settings/                envs.py (pydantic-settings)
├── migrations/                  Alembic
├── uses_cases/<name>/           def.yaml, <lang>/{train,eval}.yaml
├── artifacts/                   trained versions + job records (git-ignored)
├── packages/                    immutable packages (git-ignored)
├── docs/                        annotation guidelines, data notes, specs, plans
└── tests/
    ├── unit/                    mirrors src/app; run by default
    └── integration/             Postgres + Duckling (`-m integration`)
```

# **12. Implementation roadmap**

The roadmap now lives in [`ROADMAP.md`](ROADMAP.md).

# **13. Testing and evaluation specification**

Testing must exist at three different levels.

## **13.1 Component testing**

| Component          | Tests                                     |
| ------------------ | ----------------------------------------- |
| Language detection | Supported and unsupported languages       |
| Normalization      | Unicode, punctuation, whitespace          |
| Tokenization       | Boundaries and offsets                    |
| Duckling           | Dimensions, locale, reference time        |
| Dictionary         | Exact, normalized and fuzzy matches       |
| Patterns           | Multiple matches and invalid patterns     |
| Aggregation        | Duplicates, overlaps, precedence          |
| Intent             | Correct classification and unknown intent |
| Slots              | Mapping, missing, invalid, ambiguous      |

## **13.2 Model evaluation**

| Component             | Metrics                               |
| --------------------- | ------------------------------------- |
| Intent classification | Accuracy, precision, recall, macro F1 |
| Entity extraction     | Entity precision, recall, F1          |
| Slot mapping          | Slot exact match                      |
| Full pipeline         | End-to-end exact match                |
| Runtime               | Latency and throughput                |

Do not use accuracy alone for imbalanced intent datasets.

Report each metric per language and per intent as well as overall. For
span-bearing entities, count a prediction as correct only when entity type,
zero-based Unicode code-point start and exclusive end offsets all match the
gold annotation. Report normalized-value
accuracy separately so a correct text span with an incorrect normalized value
is distinguishable from a boundary error. Semantic labels that do not point
to a text span must be marked as labels and scored by exact label match, not
as entity spans. Use the dataset's fixed reference date and timezone when
scoring relative dates and times.

Entity recognition (layers 1–2) is scored separately from slots. Recognition reports, per type, the share of gold spans covered by a candidate of a compatible type, plus normalized-value accuracy. One Duckling datetime may cover both a gold date span and a gold time span. Slot evaluation (layers 4–5) uses the exact-span rule above.

## **13.3 Regression testing**

Maintain golden datasets with:

- Expected intent.
- Expected entities.
- Expected slots.
- Expected missing slots.
- Expected ambiguity states.

Every change to normalization, extractors, classifiers or mapping rules must run against the regression dataset.

## **13.4 Determinism requirements**

The same input, model version, configuration, reference time and timezone should produce the same structured output.

Relative date interpretation must never depend implicitly on the machine's current clock.

# **14. Engineering standards and implementation constraints**

These are global requirements, not optional suggestions.

1. Use Python type annotations throughout.
2. Use Pydantic models for external and domain-boundary contracts.
3. Keep business logic outside FastAPI route handlers.
4. Keep database access inside persistence/repository modules.
5. Define interfaces for extractors and classifiers.
6. Never expose raw third-party responses as public API contracts.
7. Never silently swallow extraction errors.
8. Preserve original text and source offsets.
9. Never mutate published model packages.
10. Version every dataset and model.
11. Separate deterministic rules from trained model behavior.
12. Keep training and inference execution logically independent.
13. Avoid global mutable model configuration.
14. Test every extractor independently.
15. Maintain evaluation datasets as regression tests.

# **15. Decisions still requiring validation**

The architecture is sufficiently defined to begin implementation, but several technical choices should remain explicitly open rather than being treated as established facts.

| Decision                                    | Current position                                                                              | Validation needed                                                   |
| ------------------------------------------- | --------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| FastText vs alternative language detector   | FastText                                                                                      | Test target languages and code-switching                            |
| spaCy model selection                       | spaCy                                                                                         | Verify language/model coverage                                      |
| FastText vs Logistic Regression for intents | Logistic Regression baseline                                                                  | Benchmark on identical datasets                                     |
| Model artifact storage                      | Local filesystem initially                                                                    | Define object storage migration                                     |
| Training execution                          | **Decided:** async, one training worker + one evaluation worker per process, JSON job records | Revisit (queue service) only for multi-host training                |
| Multi-language intent models                | Separate language-specific models initially                                                   | Evaluate multilingual datasets                                      |
| Fuzzy dictionary matching                   | RapidFuzz                                                                                     | Calibrate thresholds against false positives                        |
| Slot tagger layout                          | **Decided:** one spaCy spancat per language                                                   | Per-intent taggers not planned                                      |
| Slot / intent / language thresholds         | Per use case in `def.yaml`; calibrated values recommended by evaluation                       | Apply calibrated thresholds to artifact versions, not only packages |
| `modification_field`                        | Derived from role slots                                                                       | Add a classifier if derivation fails                                |

This distinction matters: an architecture decision is not the same thing as an empirically validated model choice.

# **16. Definition of MVP completion**

The MVP is complete when the following workflow works end to end:

**MVP acceptance checklist**

| Step                                                      | Status | Where                                                                                               |
| --------------------------------------------------------- | ------ | --------------------------------------------------------------------------------------------------- |
| Create and configure a use case                           | ✅     | `uses_cases/<name>/def.yaml`, `GET /v1/use-cases`                                                   |
| Define intents, entities and slots                        | ✅     | ontology loader with cross-checks                                                                   |
| Upload and validate annotated training data               | ✅     | dataset YAML files, `python -m app.datasets validate` (files are committed, not uploaded over HTTP) |
| Train an intent classifier                                | ✅     | `POST /v1/training`, `python -m app.classification`                                                 |
| Evaluate and publish a model package                      | ✅     | async evaluation, `python -m app.packaging`, `python -m app.registry publish`                       |
| Load the published package in inference                   | ✅     | registry deployment → active version                                                                |
| Detect language and normalize input                       | ✅     | layer 0, `/v1/detect`, `/v1/process`                                                                |
| Extract system, dictionary and pattern entities           | ✅     | layers 1–2                                                                                          |
| Classify intent and rank candidates                       | ✅     | layer 3                                                                                             |
| Map entities into semantic slots                          | ✅     | layers 4–5                                                                                          |
| Validate required and optional slots                      | ✅     | slot states, `missing_slots`                                                                        |
| Return a unified structured response                      | ✅     | `POST /v1/parse`                                                                                    |
| Reproduce results using the same model and reference time | ✅     | fixed seeds, explicit `reference_time`                                                              |
| Roll back to a previous model version                     | ✅     | `python -m app.registry rollback`                                                                   |

## **Final architectural position**

The most important decision in this entire project is the separation of three concerns:

1. **Language intelligence:** Understand the structure and linguistic properties of the text.
2. **Domain intelligence:** Understand the intents, entities and slots relevant to a particular use case.
3. **Training intelligence:** Learn, evaluate, version and publish domain-specific models.

These three layers should have explicit contracts and independent tests.

The runtime should not care whether an intent classifier was trained with Logistic Regression, FastText or another algorithm. Similarly, the Slot Engine should not care whether an entity originated from Duckling, a dictionary or an NER model.

That separation is what makes this a reusable NLU framework rather than a collection of NLP scripts.

**Next work:** see [`ROADMAP.md`](ROADMAP.md) (data targets, open decisions) and [`ARCHITECTURE.md`](ARCHITECTURE.md) §9 (known limitations).
