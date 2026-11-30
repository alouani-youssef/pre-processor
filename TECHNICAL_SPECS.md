## Technical Specification

# **NLU Engine: Unified Technical Specification**

Architecture defined

MVP specification

Version 0.1.0

| Property                  | Decision                                   |
| ------------------------- | ------------------------------------------ |
| Project                   | Pre-Processor                              |
| Language                  | Python 3.12+                               |
| Database                  | PostgreSQL 17+                             |
| Architecture              | Modular monolith                           |
| API                       | FastAPI                                    |
| NLP approach              | Hybrid deterministic + statistical         |
| Training                  | Domain-specific supervised training        |
| Language processing       | Dedicated Language Server module           |
| System entity extraction  | Duckling                                   |
| Initial intent classifier | TF-IDF + Logistic Regression               |
| Deployment model          | One active use-case package per deployment |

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
Incoming Text
     |
     v
Language Detection
     |
     v
Text Normalization
     |
     v
Tokenization / Linguistic Processing
     |
     +--------------------+
     |                    |
     v                    v
Intent Classification   Entity Extraction
     |                    |
     |               +----+-----+
     |               |    |     |
     |               v    v     v
     |            Duckling Dict Patterns
     |               |    |     |
     |               +----+-----+
     |                    |
     +---------+----------+
               |
               v
       Intent Selection
               |
               v
        Slot Mapping
               |
               v
       Slot Validation
               |
               v
       Result Aggregation
               |
               v
       Structured Response
```

The intent and entity engines operate independently. Slot mapping combines their results according to the active use-case ontology.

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

- FastText for language detection.
- spaCy for language-specific tokenization and linguistic processing.
- Scikit-learn for TF-IDF.
- SentencePiece as a future extension.
- NLTK is optional, not a required dependency.

Language support must be capability-based. Detecting Arabic does not mean that the engine automatically supports Arabic lemmatization, Darija tokenization or Arabic intent classification.

## **3.5 API contracts**

| Endpoint        | Method | Responsibility            |
| --------------- | ------ | ------------------------- |
| `/v1/detect`    | POST   | Detect language           |
| `/v1/normalize` | POST   | Normalize input           |
| `/v1/tokenize`  | POST   | Return tokens and offsets |
| `/v1/process`   | POST   | Execute language pipeline |
| `/v1/languages` | GET    | List supported languages  |
| `/health`       | GET    | Health check              |

**Critical requirement:** Always preserve original input and source offsets. If normalization changes character positions, maintain an explicit mapping between normalized and original text.

# **4. Entity extraction specification**

## **4.1 Responsibility**

The Entity Engine identifies meaningful entities in input text.

It must support multiple independent extractors and aggregate their results into a unified entity representation.

## **4.2 Extractor types**

| Extractor           | Purpose                                 | Technology     |
| ------------------- | --------------------------------------- | -------------- |
| System entities     | Dates, numbers, currency, duration      | Duckling       |
| Dictionary entities | Brands, products, categories, names     | Custom         |
| Pattern entities    | IDs, references, codes, identifiers     | Regex          |
| Statistical NER     | Context-dependent entity identification | Optional spaCy |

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
- Unknown-intent handling.
- Per-language training and evaluation.
- Class imbalance checks.
- Confidence threshold configuration.
- Immutable model versions.
- Reproducible vectorizer and classifier artifacts.

FastText can be evaluated as an alternative against the same dataset and metrics. Do not introduce it as a second mandatory classifier before establishing the baseline.

# **6. Slot engine specification**

## **6.1 Responsibility**

The Slot Engine maps extracted entities into domain-specific semantic fields.

This is an important distinction:

**Entity extraction identifies what appears in the text. Slot mapping determines what that information means for the selected intent.**

Example:

Input:

> Book a table for 3 people for 2 hours.

Entity output:

| Entity   | Value   |
| -------- | ------- |
| numeral  | 3       |
| duration | 2 hours |

Slot output:

| Slot         | Value   |
| ------------ | ------- |
| `party_size` | 3       |
| `duration`   | 2 hours |

Duckling does not know that the numeral `3` means `party_size`. The domain ontology and mapping rules establish that meaning.

## **6.2 Slot definition**

Each slot must support:

- Name.
- Data type.
- Required/optional.
- Compatible entity types.
- Default value, if explicitly configured.
- Validation rules.
- Mapping strategy.
- Ambiguity handling.

## **6.3 Slot states**

```
EMPTY
FILLED
MISSING
AMBIGUOUS
INVALID
NEEDS_CONFIRMATION
```

## **6.4 Validation**

Examples:

- `party_size` must be a positive integer.
- `date` must resolve to a valid date.
- `time` must have a valid time representation.
- `price` must have a valid currency.
- `work_mode` must match an allowed enumeration.

Slot mapping is deterministic in MVP. Do not train an ML model to perform work that a typed schema and a few explicit rules can perform more reliably.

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

| Component            | Training required? |
| -------------------- | ------------------ |
| Intent classifier    | Yes                |
| Statistical NER      | Optional           |
| Duckling             | No                 |
| Dictionary extractor | No                 |
| Regex extractor      | No                 |
| Slot mapping         | No, initially      |
| Slot validation      | No                 |
| Language detection   | Pretrained model   |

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
  "language": "en",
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
      "source": "entity"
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
| Language          | FastText          | Language detection                        |
| Language          | spaCy             | Linguistic processing                     |
| ML                | scikit-learn      | TF-IDF and classifiers                    |
| Numerical         | NumPy             | Numerical operations                      |
| Numerical         | SciPy             | Sparse matrices and scientific operations |
| Serialization     | joblib            | Model serialization                       |
| Matching          | RapidFuzz         | Fuzzy dictionary matching                 |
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
├── use_cases/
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

The roadmap follows architectural dependencies. Training should not start before the contracts and data formats are stable.

1. **Phase 1: Project foundation**
   - Initialize project and dependencies.
   - Establish configuration management.
   - Define core domain models.
   - Define typed interfaces.
   - Configure PostgreSQL and Alembic.
   - Establish testing conventions.

   Foundation

2. **Phase 2: Language Server**
   - Implement language detection.
   - Implement normalization.
   - Implement tokenization.
   - Preserve original-text offsets.
   - Implement language capability registry.
   - Add golden tests for supported languages.
3. **Phase 3: Entity extraction**
   - Implement Duckling HTTP adapter.
   - Implement dimension and locale configuration.
   - Implement dictionary extractor.
   - Implement regex extractor.
   - Implement entity aggregation.
   - Add overlap and precedence resolution.
4. **Phase 4: Dataset and annotation management**
   - Define dataset contracts.
   - Implement dataset persistence.
   - Implement annotation validation.
   - Implement versioning.
   - Implement train/validation/test splitting.
   - Add duplicate and class imbalance checks.
5. **Phase 5: Intent classification**
   - Implement TF-IDF vectorization.
   - Train Logistic Regression.
   - Implement candidate ranking.
   - Implement unknown-intent threshold.
   - Serialize artifacts.
   - Add evaluation metrics.
6. **Phase 6: Slot engine**
   - Define slot schemas.
   - Implement entity-to-slot mapping.
   - Implement type compatibility.
   - Implement required-slot detection.
   - Implement ambiguity handling.
   - Implement validation rules.
7. **Phase 7: Evaluation and packaging**
   - Implement intent evaluation.
   - Implement entity evaluation.
   - Implement slot evaluation.
   - Implement end-to-end evaluation.
   - Implement threshold calibration.
   - Create immutable model packages.
   - Implement model registry.
8. **Phase 8: Inference API**
   - Implement prediction endpoint.
   - Integrate all engines.
   - Load published model packages.
   - Implement version selection.
   - Implement unified response.
   - Add diagnostics and performance metrics.

## **12.1 First sprint: concrete implementation tasks**

I would start with the following tasks, in this order:

| #   | Task                           | Acceptance criteria                              |
| --- | ------------------------------ | ------------------------------------------------ |
| 1   | Initialize repository          | Reproducible environment and lockfile            |
| 2   | Define core contracts          | Typed request, entity, intent and slot models    |
| 3   | Configure use case             | Load and validate one domain configuration       |
| 4   | Implement Duckling client      | HTTP integration with timeout and error handling |
| 5   | Implement dictionary extractor | Exact and normalized matching                    |
| 6   | Implement pattern extractor    | Regex matching with source offsets               |
| 7   | Implement entity aggregator    | Deduplication and conflict handling              |
| 8   | Implement golden tests         | Repeatable extraction results                    |

Sprint 1 should not include intent model training yet. Establishing reliable extraction contracts first will make the subsequent training and evaluation work much less painful.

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
| Statistical NER                             | Optional                                    | Evaluate dictionary/rule coverage first           |
| Model artifact storage                      | Local filesystem initially                  | Define object storage migration                   |
| Training execution                          | Synchronous initially                       | Introduce worker if training duration warrants it |
| Multi-language intent models                | Separate language-specific models initially | Evaluate multilingual datasets                    |
| Fuzzy dictionary matching                   | RapidFuzz                                   | Calibrate thresholds against false positives      |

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
