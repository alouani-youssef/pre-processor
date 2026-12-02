## Technical Specification

# **NLU Engine: Unified Technical Specification**

Architecture defined

MVP specification

Version 0.2.0

| Property                  | Decision                                   |
| ------------------------- | ------------------------------------------ |
| Project                   | Pre-Processor                              |
| Language                  | Python 3.12 (pinned `>=3.12,<3.13` for FastText) |
| Database                  | PostgreSQL 17+                             |
| Architecture              | Modular monolith                           |
| API                       | FastAPI                                    |
| NLP approach              | Extractive: deterministic entity extraction + trained intent and slot models |
| Training                  | Domain-specific supervised training        |
| Language processing       | Dedicated Language Server module           |
| System entity extraction  | Duckling                                   |
| Initial intent classifier | TF-IDF + Logistic Regression (per language) + `none` intent |
| Slot extraction           | Trained sequence tagger: shared CRF per language (`python-crfsuite`) |
| Language detection        | FastText `lid.176.ftz` (`fasttext-numpy2-wheel`) |
| Languages                 | English, French                            |
| Deployment model          | One active use-case package per deployment |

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
Incoming text + reference_time + timezone (+ optional language)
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

Layers 0–2 are use-case independent and know nothing about intents or slots. Layers 3–5 use the active use-case ontology and trained models. See [`ARCHITECTURE.md`](ARCHITECTURE.md) for each layer's responsibilities.

# **3. Language Server specification**

## **3.1 Responsibility**

The Language Server provides reusable language-processing capabilities independently of the active use case.

It must not contain restaurant-specific, job-specific or customer-support-specific logic.

## **3.2 Modules**

| Module                | Responsibilities                            |
| --------------------- | ------------------------------------------- |
| Detection             | Language identification and confidence      |
| Normalization         | Unicode, whitespace, punctuation and casing |
| Tokenization          | Token boundaries and source offsets         |
| Segmentation          | Sentence boundaries                         |
| Linguistic processing | Lemmatization and stemming                  |
| Vectorization         | TF-IDF and vocabulary transformation        |
| Model management      | Language model loading and versioning       |

## **3.3 Implementation structure**

```
language/
├── detection/
│   ├── detector.py
│   ├── fasttext_detector.py
│   └── language_registry.py
│
├── normalization/
│   ├── unicode.py
│   ├── punctuation.py
│   ├── whitespace.py
│   └── locale.py
│
├── tokenization/
│   ├── tokenizer.py
│   ├── sentence_segmenter.py
│   └── offset_mapping.py
│
├── linguistic/
│   ├── lemmatization.py
│   └── stemming.py
│
├── vectorization/
│   ├── tfidf.py
│   └── vocabulary.py
│
├── models/
│   └── model_registry.py
│
└── service.py
```

## **3.4 Initial implementation decisions**

- FastText `lid.176.ftz` for language detection, via `fasttext-numpy2-wheel` (Python 3.12).
- spaCy for tokenization and linguistic processing (`en`, `fr`). The medium models (`en_core_web_md`, `fr_core_news_md`) provide the word vectors used for word-vector cluster features.
- Scikit-learn for TF-IDF.
- SentencePiece as a future extension.
- NLTK is optional, not a required dependency.

**Language policy:**
1. If the request specifies `language`, use it.
2. Otherwise detect it.
3. If the language is unsupported, or detection confidence is below the configured threshold, return an explicit unsupported/uncertain-language result. Never fall back to a guessed language.

Language support must be capability-based. Detecting Arabic does not mean that the engine automatically supports Arabic lemmatization, Darija tokenization or Arabic intent classification.

## **3.5 API contracts**

| Endpoint        | Method | Responsibility            |
| --------------- | ------ | ------------------------- |
| `/v1/detect`    | POST   | Detect language           |
| `/v1/normalize` | POST   | Normalize input           |
| `/v1/tokenize`  | POST   | Return tokens and offsets |
| `/v1/process`   | POST   | Execute language pipeline |
| `/v1/languages` | GET    | List supported languages  |
| `/v1/models`    | GET    | List servable models as `<use_case>:<version>` with `active`/`loaded` flags |
| `/v1/parse?model=<use_case>[:<version>]` | POST | Run full NLU inference for one use case (active or requested version) |
| `/v1/evaluate?model=<use_case>[:<version>]`  | POST   | Evaluate a model version |
| `/v1/use-cases` | GET    | Use cases available for training (datasets, trainable languages, models) |
| `/v1/training`  | POST   | Queue training of a use case; `202` with the model reference |
| `/v1/training/{model}` | GET | Training job status for `<use_case>:<version>` |
| `/v1/models/{model}/metrics` | GET | Evaluation and training metrics of a model version |
| `/health`       | GET    | Health check              |

`GET /v1/use-cases` lists every registered use case with `ontology_version`, `languages`,
per-language `datasets` (`{"train": bool, "eval": bool}`), `trainable_languages` (both splits
present) and `models` (servable `<use_case>:<version>` references, newest first). Folders that
fail to load appear with `valid: false` and `error`.

`POST /v1/training` accepts a registered use case and optional language subset and version:

```json
{"use_case": "reservation_management", "language": "all", "version": "20261202T134501123456Z"}
```

`language` defaults to `all`; `version` is optional, generated when omitted, and may not be
`latest`. Training is asynchronous. The request is validated synchronously: missing use cases or
datasets return `404`, invalid ontology, datasets, language or version return `422`, and a
version already bound to different inputs (trained or queued) returns `409`. Otherwise it answers
`202`:

```json
{"accepted": true, "model": "reservation_management:20261202T134501123456Z", "status": "queued", "reused": false, "status_url": "/v1/training/reservation_management:20261202T134501123456Z"}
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

`GET /v1/models/{model}/metrics` (`latest` allowed) returns `{"model", "evaluation",
"evaluated_at", "training"}`: the end-to-end evaluation report (`null` until evaluated) and the
per-language classifier and slot metrics written at training time. Unknown models return `404`.
Design: `docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md`.

`POST /v1/evaluate?model=<use_case>[:<version>]&calibrate=true` evaluates one model version. A bare name or `latest` uses the active served version, then the `MODEL_VERSIONS` pin, then the latest complete artifact version; `calibrate` defaults to `true`. The use-case name must resolve to a direct child of the configured `USE_CASES_DIR` (default `uses_cases`). The endpoint reads `def.yaml` and each configured language's `eval.yaml`, then evaluates with `ARTIFACTS_DIR` and the configured Duckling service. It runs synchronously and returns the same report shape as `python -m app.evaluation`. Missing use cases, ontology files, datasets, or model artifacts return `404`; invalid ontology YAML returns `422`.

**Use case identity.** A use case is `USE_CASES_DIR/<name>/def.yaml` whose `name:` equals `<name>`. Folders that disagree are not served and are reported by `/ready` as `inference:<name>`.

**Multi-use-case inference.** `POST /v1/parse?model=<use_case>[:<version>]` selects the model with one required query parameter: the model name is the use case name, and the optional `:<version>` suffix pins a version (e.g. `reservation_management:v1.0.0`). References are normalized like Docker tags: a bare name becomes `<use_case>:latest`, and `latest` resolves to the active version. `latest` is reserved and cannot be used as a trained version (`POST /v1/training` returns `422`). The parse response `metadata.model` is the resolved reference. A missing or malformed reference (`:v1`, `name:`, `a:b:c`) returns `422`. The body is the parse request (`text`, `reference_time`, `timezone`, `options`). The language is always detected (layer 0) and cannot be supplied; without a working language detector `/v1/parse` returns `503`. Models are keyed by `(use_case, version)`. Each use case's active version is resolved as: `MODEL_VERSIONS` pin → active registry deployment → newest package → artifact version covering the most languages (newest first). Active versions load at startup and are never evicted; other versions load on first request and at most `MAX_LOADED_VERSIONS` of them stay in memory (LRU). Unknown use case or version: `404`; use case without a servable model, or a model that fails to load: `503`. The response `metadata` carries `use_case` and `model_version`.

`GET /v1/models` returns `{"models": [{"model": "<use_case>:<version>", "use_case", "version", "active", "loaded"}]}`, one entry per servable model, the active one first within each use case and then newest version first. Use cases with no trained model have no entries. It does not list evaluation runs or training jobs. `/ready` reports `inference` ok when at least one use case is served. Design: `docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md`.

**Critical requirement:** Always preserve original input and source offsets. If normalization changes character positions, maintain an explicit mapping between normalized and original text.

# **4. Entity extraction specification**

## **4.1 Responsibility**

The Entity Engine identifies meaningful entities in input text.

It must support multiple independent extractors and aggregate their results into a unified entity representation.

## **4.2 Extractor types**

| Extractor           | Entity types                                 | Technology              |
| ------------------- | -------------------------------------------- | ----------------------- |
| System entities     | `number`, `time` (split into `date` / `time`) | Duckling               |
| Pattern entities    | `reference`, `email`, `phone`, `rating`      | Regex (+ `phonenumbers`) |
| Dictionary entities | `status` and other closed lists              | Custom + RapidFuzz      |
| Free spans          | `person`, `text`                             | None: found only by the trained slot tagger (§6) |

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

| Type        | Normalized value                    | Constraint keys                                   |
| ----------- | ----------------------------------- | ------------------------------------------------- |
| `number`    | integer (decimal where allowed)     | `min`, `max`, `integer`                           |
| `date`      | `YYYY-MM-DD`                        | `not_before`, `not_after`, `max_days_ahead`       |
| `time`      | `HH:MM` 24h (range: `{from, to}`)   | `between`, `step_minutes`                         |
| `phone`     | E.164                               | `default_region`, `allowed_regions`               |
| `email`     | lowercase                           | none                                              |
| `reference` | uppercase                           | `pattern`                                         |
| `status`    | canonical value                     | values from `allowed_values`                      |
| `rating`    | `{value, scale}`                    | `scales`                                          |
| `person`    | exact text                          | `min_tokens`, `max_tokens`, `max_length`          |
| `text`      | exact text                          | `min_length`, `max_length`                        |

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

- One **shared sequence tagger per language** (CRF, `python-crfsuite`), trained on span annotations converted to BIO tags whose labels are slot names, including role slots such as `previous_value` / `new_value`.
- Token inputs:
  - token, lowercase, prefixes and suffixes, shape
  - neighbouring tokens (±2)
  - overlapping entity types and whether those entities satisfy the constraints
  - word-vector cluster IDs
  - the predicted intent
- After tagging, only slots defined for the predicted intent are kept.
- Slot candidate confidence = the tagger's marginal probability, averaged over the span's tokens.
- A per-intent tagger layout is benchmarked against the shared tagger (§15).

## **6.5 Slot resolution, selection and states**

1. A tagged span takes the normalized value of the overlapping entity of a compatible type. `text` and `person` slots take the exact span text.
2. **Selection rule:** the value is the highest-confidence candidate that satisfies the entity constraints and is at or above the slot confidence threshold. If none qualifies, the value is `null`.
3. States:
   - `filled`: a candidate qualifies
   - `needs_confirmation`: it qualifies but breaks a slot-level business constraint
   - `invalid`: every candidate breaks an entity constraint
   - `missing` (required) or `empty` (optional): no candidate at or above the threshold
   - `ambiguous`: two qualifying candidates with near-equal confidence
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

| Component                         | Training required?                 |
| --------------------------------- | ---------------------------------- |
| Intent classifier (+ `none`)      | Yes                                |
| Label classifiers                 | Yes                                |
| Slot tagger                       | Yes                                |
| Word-vector clusters              | Yes (k-means, fixed seed)          |
| Duckling                          | No                                 |
| Dictionary extractor              | No                                 |
| Pattern extractor                 | No                                 |
| Slot resolution and constraints   | No (configuration)                 |
| Language detection                | Pretrained model                   |

Training artifacts are stored separately from immutable packages at
`ARTIFACTS_DIR/<use_case>/<model_version>/classifiers/<language>/` and
`ARTIFACTS_DIR/<use_case>/<model_version>/slots/<language>/`. The REST training endpoint writes
both model families into one version directory only after both complete successfully. The package
builder reads the exact artifact version named by its `--version` argument. Inference serves
every registered use case; a version trained for a subset of languages serves only those
languages (see §3.5 for active-version resolution).

## **7.5 Model package**

Each published model version should contain:

```
model-package/
├── manifest.json
├── ontology.json
├── preprocessing.json
├── extraction-rules.json
├── intent-model/
│   ├── classifier.joblib
│   └── vectorizer.joblib
├── evaluation.json
└── metadata.json
```

Model artifacts live outside PostgreSQL, in the filesystem or object storage. PostgreSQL stores metadata, checksums, versions and references.

Packages must be immutable after publication.

# **8. Unified inference contract**

## **8.1 Request**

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
  "missing_slots": [],
  "metadata": {
    "model_version": "1.0.0",
    "processing_time_ms": 18
  }
}
```

This is the public contract. Internal engine outputs should have their own typed schemas and must not be coupled directly to HTTP response serialization.

# **9. Database specification**

## **9.1 Core tables**

| Table                | Responsibility                  |
| -------------------- | ------------------------------- |
| `use_cases`          | Domain definitions              |
| `intents`            | Intent ontology                 |
| `entities`           | Entity ontology                 |
| `entity_values`      | Dictionary values               |
| `entity_patterns`    | Regex and pattern configuration |
| `slots`              | Slot definitions                |
| `intent_slots`       | Intent-slot relationships       |
| `datasets`           | Dataset identity                |
| `dataset_versions`   | Immutable dataset versions      |
| `training_examples`  | Annotated utterances            |
| `entity_annotations` | Entity annotations              |
| `training_jobs`      | Training execution history      |
| `model_versions`     | Model version registry          |
| `model_artifacts`    | Artifact metadata and checksums |
| `evaluation_runs`    | Evaluation history              |
| `evaluation_metrics` | Metrics by component            |
| `deployments`        | Active model package references |

## **9.2 Database rules**

- PostgreSQL is the source of truth for configuration and metadata.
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

| Category          | Dependency        | Purpose                                   |
| ----------------- | ----------------- | ----------------------------------------- |
| Runtime           | Python 3.12+      | Application runtime                       |
| API               | FastAPI           | HTTP API                                  |
| API               | Uvicorn           | ASGI server                               |
| Contracts         | Pydantic          | Data validation                           |
| Configuration     | pydantic-settings | Environment configuration                 |
| Database          | PostgreSQL 17+    | Persistent storage                        |
| ORM               | SQLAlchemy 2.x    | Database access                           |
| Driver            | psycopg 3         | PostgreSQL driver                         |
| Migrations        | Alembic           | Schema migrations                         |
| HTTP              | httpx             | Duckling communication                    |
| Language          | fasttext-numpy2-wheel | FastText language detection (Python 3.12) |
| Language          | spaCy             | Linguistic processing                     |
| ML                | scikit-learn      | TF-IDF and classifiers                    |
| Numerical         | NumPy             | Numerical operations                      |
| Numerical         | SciPy             | Sparse matrices and scientific operations |
| Serialization     | joblib            | Model serialization                       |
| Matching          | RapidFuzz         | Fuzzy dictionary matching                 |
| ML                | python-crfsuite   | Slot sequence tagger (CRF)                |
| Validation        | phonenumbers      | Phone parsing and E.164 normalization     |
| Configuration     | PyYAML            | Use-case and dataset files                |
| Testing           | pytest            | Test framework                            |
| Testing           | pytest-cov        | Coverage                                  |
| Quality           | Ruff              | Linting and formatting                    |
| Typing            | mypy              | Static type checking                      |
| Environment       | uv                | Dependency management                     |
| Entity extraction | Duckling          | System entity extraction                  |
| Future            | SentencePiece     | Subword tokenization                      |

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

The following is the proposed repository structure.

```
nlu-engine/
│
├── pyproject.toml
├── uv.lock
├── alembic.ini
├── README.md
│
├── src/
│   └── nlu/
│       │
│       ├── api/
│       │   ├── routes/
│       │   ├── dependencies.py
│       │   └── middleware.py
│       │
│       ├── core/
│       │   ├── contracts/
│       │   ├── domain/
│       │   ├── exceptions/
│       │   └── config/
│       │
│       ├── language/
│       │   ├── detection/
│       │   ├── normalization/
│       │   ├── tokenization/
│       │   ├── linguistic/
│       │   ├── vectorization/
│       │   ├── models/
│       │   └── service.py
│       │
│       ├── extraction/
│       │   ├── duckling/
│       │   ├── dictionary/
│       │   ├── patterns/
│       │   └── aggregation/
│       │
│       ├── intent/
│       │   ├── vectorization/
│       │   ├── classifiers/
│       │   └── ranking/
│       │
│       ├── slots/
│       │   ├── mapping/
│       │   └── validation/
│       │
│       ├── training/
│       │   ├── datasets/
│       │   ├── annotation/
│       │   ├── pipelines/
│       │   └── evaluation/
│       │
│       ├── registry/
│       ├── persistence/
│       └── main.py
│
├── migrations/
│
├── uses_cases/
│   └── examples/
│
├── artifacts/
│
└── tests/
    ├── unit/
    ├── integration/
    ├── contract/
    └── fixtures/
```

Important: directories should become modules when actual implementation exists. Do not create dozens of empty Python packages just to satisfy a diagram.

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

| Decision                                    | Current position                            | Validation needed                                 |
| ------------------------------------------- | ------------------------------------------- | ------------------------------------------------- |
| FastText vs alternative language detector   | FastText                                    | Test target languages and code-switching          |
| spaCy model selection                       | spaCy                                       | Verify language/model coverage                    |
| FastText vs Logistic Regression for intents | Logistic Regression baseline                | Benchmark on identical datasets                   |
| Model artifact storage                      | Local filesystem initially                  | Define object storage migration                   |
| Training execution                          | Synchronous initially                       | Introduce worker if training duration warrants it |
| Multi-language intent models                | Separate language-specific models initially | Evaluate multilingual datasets                    |
| Fuzzy dictionary matching                   | RapidFuzz                                   | Calibrate thresholds against false positives      |
| Slot tagger layout                          | Shared CRF per language                     | Benchmark against per-intent CRFs                 |
| Slot / intent / language thresholds         | Configured per use case                     | Calibrate on eval sets                            |
| `modification_field`                        | Derived from role slots                     | Add a classifier if derivation fails              |

This distinction matters: an architecture decision is not the same thing as an empirically validated model choice.

# **16. Definition of MVP completion**

The MVP is complete when the following workflow works end to end:

**MVP acceptance checklist**

0 / 14 completed

0%

Create and configure a use case

Define intents, entities and slots

Upload and validate annotated training data

Train an intent classifier

Evaluate and publish a model package

Load the published package in inference

Detect language and normalize input

Extract system, dictionary and pattern entities

Classify intent and rank candidates

Map entities into semantic slots

Validate required and optional slots

Return a unified structured response

Reproduce results using the same model and reference time

Roll back to a previous model version

## **Final architectural position**

The most important decision in this entire project is the separation of three concerns:

1. **Language intelligence:** Understand the structure and linguistic properties of the text.
2. **Domain intelligence:** Understand the intents, entities and slots relevant to a particular use case.
3. **Training intelligence:** Learn, evaluate, version and publish domain-specific models.

These three layers should have explicit contracts and independent tests.

The runtime should not care whether an intent classifier was trained with Logistic Regression, FastText or another algorithm. Similarly, the Slot Engine should not care whether an entity originated from Duckling, a dictionary or an NER model.

That separation is what makes this a reusable NLU framework rather than a collection of NLP scripts.

**Recommended next implementation milestone:** turn Sections 2–9 into concrete Python contracts and SQLAlchemy models, then implement the Language Server and Duckling adapter against those contracts. This gives the rest of the system stable interfaces to build on.
