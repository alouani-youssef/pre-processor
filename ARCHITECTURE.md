# Architecture

Pre-Processor is a trainable, **extractive** NLU engine inspired by Botpress V12's intent and slot extraction. It takes one message and returns its language, its intent, the entities it contains, and the intent's slots, each slot with a typed value, a confidence and a state. Each use case is trained from its own annotated examples, and one process serves every registered use case side by side.

This document describes **how the system is built and how it runs**. [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md) holds the contracts and the HTTP reference, [`ROADMAP.md`](ROADMAP.md) the build history and open work, and [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md) how training data is annotated. Per-feature designs live in [`docs/superpowers/specs/`](docs/superpowers/specs/).

---

## 1. Principles

| Principle                        | Meaning here                                                                                                                                                                                                                                                 |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Extractive only**              | Every value is copied from the message or chosen from a fixed list. No generated or paraphrased text, and no LLMs.                                                                                                                                           |
| **Slots are learned**            | Which part of a message fills which slot is decided by a **trained span tagger**, not by rules. Extractors such as Duckling supply clues and typed values, not answers.                                                                                      |
| **Layers with contracts**        | Each layer has typed inputs and outputs (`app.core.contracts`, frozen Pydantic models) and its own tests. HTTP schemas (`app.api.schemas`) are mapped from the contracts, never reused directly.                                                             |
| **Types drive extraction**       | Every entity has a type (`number`, `date`, `time`, `phone`, `email`, `reference`, `status`, `rating`, `person`, `text`). The type decides which extractor supplies candidates, what a span covers, how the value is normalized, and which constraints apply. |
| **Nothing silently dropped**     | A candidate that loses (an overlap, a constraint, low confidence, ambiguity) is kept with a reason in `rejected`.                                                                                                                                            |
| **Deterministic**                | The same text, model version, configuration, `reference_time` and timezone produce the same output. The server clock is never read for relative dates; training uses fixed seeds.                                                                            |
| **Never guesses**                | An unsupported or uncertain language, or an intent under the threshold, is an explicit answer, not a fallback guess.                                                                                                                                         |
| **Stops at a structured result** | The engine does not reply to the user, keep conversation memory, or act on bookings. The caller does that, using the slot states.                                                                                                                            |

## 2. The inference pipeline

```text
 POST /v1/parse?model=<use_case>[:<version>]
 body: text + reference_time + timezone (+ options)
   │
   ▼  0. LANGUAGE IDENTIFICATION & PREPROCESSING            app.language
   │      FastText (masked input) → detected | unsupported | uncertain
   │      normalization with offset map · spaCy tokens
   ▼  1. ENTITY RECOGNITION                                  app.extraction
   │      pass 1: patterns + status dictionary
   │      pass 2: Duckling on the text with pattern spans blanked
   │      → overlap resolution by precedence (losers kept)
   ▼  2. ENTITY NORMALIZATION & CONSTRAINTS                  app.extraction.constraints
   │      typed values · date/time parts · per-slot "fits" flags
   ▼  3. INTENT & LABEL CLASSIFICATION  (trained)            app.classification
   │      TF-IDF + LogReg per language → intent or none; message labels
   ▼  4. SLOT TAGGING  (trained)                             app.slots.tagger
   │      spaCy spancat → (slot, span, score), filtered to the intent's slots
   ▼  5. SLOT RESOLUTION & STATES                            app.slots.resolution
   │      span + overlapping typed entity → value · constraints · threshold · states
   ▼  ParseResponse: language, intent, intents, entities, slots, labels,
                     missing_slots, metadata {model, use_case, model_version, processing_time_ms}
```

Layers 0–2 know nothing about intents or slots. Layers 3–5 read the use-case ontology and the trained models of the selected version. The orchestration is `app.inference.engine.InferenceEngine.parse`.

**Early exits.** If layer 0 does not return `detected`, or the version has no models for the detected language (a version trained for `en` only, asked a French message), the response has `language` set and empty `intent`, `intents`, `entities`, `slots` and `labels`. It is still a `200`.

### Layer 0: Language identification & preprocessing

- **Language policy.** The language is **always detected**; requests cannot name one.
  1. Tokens containing a digit or `@` are dropped before prediction (`mask_for_detection`): references, phones and emails carry no language signal and dilute FastText's scores. An empty masked text is `uncertain`.
  2. FastText `lid.176.ftz` predicts the top `k` labels.
  3. If the top raw score is below `LANGUAGE_FLOOR` (0.30) → `uncertain` (a weak guess is no evidence of any language).
  4. If the top label is not a supported language → `unsupported`.
  5. Confidence is **relative**: top score ÷ the summed scores of the supported languages among the candidates. Below `LANGUAGE_THRESHOLD` (0.80) → `uncertain`. Otherwise `detected`.
- **Supported languages:** `en`, `fr`, declared per capability (`app.language.capabilities`: detection, normalization, tokenization). `ar` data exists but is not served.
- **Normalization** (`app.language.processing.normalization`): NFC per grapheme cluster → curly quotes to straight → whitespace runs to one space (stripped) → `!`/`?` runs to one character → a per-character lowercase copy. Accents are kept. The original text is never modified; `spans[i]` maps normalized character `i` back to its `[start, end)` range in the original.
- **Tokenization:** the spaCy tokenizer of `en_core_web_md` / `fr_core_news_md`. Each token carries original **and** normalized offsets plus word features (`lower`, `shape`, `prefix`, `suffix`, `is_alpha`, `is_digit`, `is_punct`, `like_num`, `has_vector`).

### Layer 1: Entity recognition

Extractors implement `EntityExtractor` (`app.core.interfaces`) and return `Entity` candidates with original offsets and provenance (`extractor`). They run in **two passes** (`app.extraction.candidates.extract_candidates`):

1. **Patterns and dictionary** on the original text.
2. **Duckling** on a copy where every `reference`, `email`, `phone` and `rating` span is blanked out, so Duckling never reads a number inside `BK-2026-1042` or a phone.

| Extractor           | Types                    | Notes                                                                                                                                                                                                                                                          |
| ------------------- | ------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `pattern.reference` | `reference`              | `REF-33214`, `BK-2026-1042` (2–4 letter prefix + digit groups), or plain digits after a cue word ("reference", "n°"); normalized uppercase                                                                                                                     |
| `pattern.email`     | `email`                  | Normalized lowercase                                                                                                                                                                                                                                           |
| `pattern.phone`     | `phone`                  | `phonenumbers`, default region `MA` for numbers without a country code, normalized to E.164                                                                                                                                                                    |
| `pattern.rating`    | `rating`                 | "4/5", "5 stars", "5 étoiles", "10/10" → `{value, scale}`                                                                                                                                                                                                      |
| `dictionary.status` | `status`                 | The use case's `status` entity: per-language `aliases` → canonical `allowed_values`. Exact, then normalized, then fuzzy (RapidFuzz `ratio` ≥ 93, only for surface forms of 5+ characters)                                                                      |
| `duckling`          | `number`, `date`, `time` | HTTP, one request per dimension (`number`, `time`), locale `en_US` / `fr_FR`, the request's `reference_time` and timezone, `DUCKLING_TIMEOUT_SECONDS`. A datetime is split into `date` and `time` parts pointing at the same span; intervals give `{from, to}` |

There is no extractor for `person` or `text`: those are found only by the slot tagger (Botpress's `any` type).

**Overlap resolution** (`app.extraction.aggregation.resolve`):

- Exact duplicates are merged, keeping both provenances.
- A candidate overlapping a kept candidate from a **different** extractor of strictly better rank loses and goes to `rejected` with the reason. Precedence, best first: `pattern.reference` > `pattern.email` > `pattern.phone` > `pattern.rating` > `dictionary.status` > `duckling.date` = `duckling.time` > `duckling.number`.
- Candidates of the **same** extractor never compete (Duckling's date and time parts, a range and its ends), so the tagger still sees every reading.

### Layer 2: Entity normalization & constraints

| Type             | Normalized value                                                    |
| ---------------- | ------------------------------------------------------------------- |
| `number`         | int (decimal where allowed); open-ended counts (">6") as `{min: 7}` |
| `date`           | `YYYY-MM-DD`                                                        |
| `time`           | `HH:MM` 24h, with grain; ranges `{from, to}`                        |
| `phone`          | E.164                                                               |
| `email`          | lowercase                                                           |
| `reference`      | uppercase                                                           |
| `status`         | canonical value                                                     |
| `rating`         | `{value, scale}`                                                    |
| `person`, `text` | the exact text                                                      |

`app.extraction.constraints.check` evaluates each candidate against the **entity-level constraints** (section 4) of every entity of a compatible type and records the result in `entity.metadata["fits"]` (entity name → list of violations). Layer 5 reads those flags; a candidate that breaks an entity constraint is never selected.

### Layer 3: Intent & label classification (trained)

- **Model** (`app.classification.model.TextClassifier`), one per language and task:
  - input: the normalized, lowercased text with every digit run replaced by `0` (so `REF-33291` and `REF-55912`, or "4 people" and "6 people", look alike). The rating classifier keeps digits;
  - features: a `FeatureUnion` of word TF-IDF (1–2-grams) and character TF-IDF (`char_wb`, 2–5-grams), both `sublinear_tf`;
  - classifier: `LogisticRegression(C=10, class_weight="balanced", max_iter=2000, random_state=0)`. `C=10` sharpens probabilities across 11 intents; with the default `C=1` the median top probability was 0.41.
- **Intent decision** (`IntentClassifier`): the top 5 candidates are returned; the intent is `null` when the best candidate is the built-in `none` class (trained on out-of-scope examples) **or** scores below `thresholds.intent`.
- **Message labels:** `policy_topic` (trained on 11 topic groups) and `feedback_rating` (1–5). An explicit rating written in the message (`explicit_rating`) wins over the rating classifier. `modification_field` is derived from the role slots in layer 5.

### Layer 4: Slot tagging (trained)

**Model:** one spaCy **`spancat_singlelabel`** pipeline per language (`app.slots.tagger.SlotTagger`), chosen over a CRF with the owner (design: `docs/superpowers/specs/2026-11-30-slot-tagger-design.md`).

| Part             | Setting                                                                                                                                |
| ---------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Candidate spans  | every n-gram of 1–16 tokens (`spacy.ngram_suggester.v1`); the longest annotated span is 16 tokens                                      |
| Overlap          | `allow_overlap = false`: one slot per span, spans never overlap                                                                        |
| Embedding        | `MultiHashEmbed.v2`, width 96, over `NORM`, `PREFIX`, `SUFFIX`, `SHAPE`, **plus the 300-dim static vectors** of the medium spaCy model |
| Encoder          | `MaxoutWindowEncoder.v2`, width 96, window 1, depth 4, 3 maxout pieces                                                                 |
| Reducer / scorer | `mean_max_reducer` (hidden 128), `Softmax.v2`                                                                                          |
| Labels           | every slot name annotated as a span, including role slots (`previous_value`, `new_value`)                                              |

- **Extractor clues without a custom architecture:** before tagging, the tokens of each extracted entity get a placeholder `NORM` (`__time__`, `__reference__`, `__number__`, …). "7 PM" and "8:30 PM" look alike to the model, while shape and word vectors still come from the words.
- **The intent is not a model input** (a window encoder cannot see a marker at the start of a long message). Predicted spans are **filtered** to the slots the predicted intent defines (`allowed_labels`).
- **Confidence** of a span is its spancat score, clipped to `[0, 1]`.
- **Training:** fixed seed (0), dropout 0.2, minibatches of 16, up to 40 epochs. Early stopping on exact-span F1 of a **dev split carved from training, grouped by base sentence** (no variant of a dev sentence is trained on); never before epoch 15, then after 8 epochs without improvement. The best epoch is kept. Training needs Duckling, because the entity clues come from the same two-pass extraction as at runtime.

### Layer 5: Slot resolution & states

For each slot the predicted intent defines (`app.slots.resolution.resolve_slots`):

1. **Candidates:** the tagged spans labelled with the slot.
2. **Value:** a typed slot takes the normalized value of the overlapping entity of a compatible type (`no <type> value in "…"` otherwise). A `text` or `person` slot takes the exact span text.
3. **Selection:** candidates are sorted by confidence. Below `thresholds.slot` they are rejected; among the rest, those breaking an entity constraint are rejected; the best remaining one wins.
4. **State:**

| Situation                                                                    | `value`   | `status`                                                        |
| ---------------------------------------------------------------------------- | --------- | --------------------------------------------------------------- |
| No candidate at all                                                          | `null`    | `missing` if required, else `empty` (`reason: "not mentioned"`) |
| Candidates exist, all below the threshold                                    | `null`    | `missing` / `empty` (`reason: "below threshold (best 0.42)"`)   |
| Above the threshold, but every one breaks an **entity** constraint           | `null`    | `invalid`                                                       |
| Another valid candidate with a **different value** within `0.10` of the best | `null`    | `ambiguous` (both listed in `rejected`)                         |
| The best candidate breaks a per-intent **slot (business)** constraint        | its value | `needs_confirmation`                                            |
| Otherwise                                                                    | its value | `filled`                                                        |

Every slot reports `confidence`, a `reason` when it is not `filled`, and the `rejected` candidates (value, offsets, confidence, reason). Required slots that end `missing` are listed in `missing_slots`.

## 3. The ontology (domain configuration)

One YAML file per use case at `uses_cases/<name>/def.yaml`, loaded and cross-checked by `app.use_cases.loader.load_use_case` into the `UseCase` contract:

- `name` (must equal the folder name), `version` (ontology version, an integer), `languages`
- `thresholds`: `language`, `intent`, `slot`
- **intents** (the `none` intent is built in and never declared)
- **entities**: name, **type**, description, `allowed_values` and per-language `aliases` for `status`, **entity-level constraints**
- **labels**: message-level classifications with a fixed value list (optionally grouped, as `policy_topic`)
- **slots per intent**: `accepted_entities` (or `accepted_labels`), `required`, accepted roles, **slot-level constraints**

The loader rejects unknown references (a slot accepting an undeclared entity, slots under an undeclared intent), duplicate names, and unknown constraint keys for a type.

### Document use cases

Long texts (job postings) are split into lines, each line gets a segment label, and document labels are predicted from chosen fields and segments. A use case is a document use case when its `def.yaml` has `segments:`; all keys below are optional, so message use cases are unaffected.

```yaml
input_fields: [title]                  # request fields besides `text` (always present)
segments:
  splitter: lines                      # the only splitter so far
  labels: [about, responsibilities, req_must, req_nice, benefits, …]   # `unknown` is built in (abstain)
dictionaries:
  skills: {file: dictionaries/skills.yaml}
labels:
  - name: seniority
    allowed_values: [junior, mid, senior, staff, principal, lead, unstated]
    applies_to: [job.posting]          # intents it is predicted for; empty = all but `none`
    input: {fields: [title, text], segments: [req_must]}   # `segments` replaces `text` by those lines
    rules: {file: dictionaries/title_rules.yaml, key: seniority}   # keyword rules, run first
    unstated: unstated                 # value when the classifier abstains or gold is missing
```

`load_use_case` also checks the referenced files: paths must be relative and stay inside the use-case folder, files must exist, and every rule needs a valid `pattern` and a `value` among the label's `allowed_values`.

**Training, serving and evaluation (step 1: labels).** `POST /v1/training` runs `app.documents.training` for a document use case instead of the message trainers: each label is a frozen-encoder classifier (`EncoderClassifier`) on pooled embeddings (`PooledEncoder`: the mean of ≤200-word line chunks, so text past the 512-token window is not dropped), with a threshold picked by cross-validation for `precision_target` (default 0.90); predictions of the label's `unstated` value never count towards precision. Keyword rules, when declared, run first. With one intent in the data the intent is fixed (confidence 1.0). Artifacts: `classifiers/<lang>/labels/<label>.joblib` and `classifiers/<lang>/metrics.json`; the manifest says `kind: document`. The model store serves such versions with `app.inference.document.DocumentEngine` (artifacts only, not packages): label slots take the label value (`source: label`), or the `unstated` fallback (`source: default`), or stay `empty`; entity slots stay `empty` until span extraction is trained. `/v1/parse` accepts texts up to 50,000 characters and optional `fields` (checked against `input_fields`; unknown ones are `422`). The evaluation job writes a document scorecard (`app.evaluation.documents`): per label precision on emitted values, recall over stated gold values, coverage, accuracy, macro-F1, and per-class scores. Design: `docs/superpowers/specs/2026-12-04-document-trainer-design.md`.

The generic building blocks live in `app.documents` (document dataset contract, line segmenter with headings and bullets, exact dictionary matcher with code-aware boundaries and per-alias `ambiguous` flags, keyword rules gated on training precision), `app.classification.encoder` (sentence-encoder classifier: frozen embeddings, a TF-IDF + embedding hybrid, or a SetFit-method fine-tune on CPU) and `app.evaluation.precision` (thresholds picked by grouped cross-validation for a target precision; below them a classifier abstains, since a missing value is better than a wrong one).

| Use case                 | Ontology version | Languages                               | Intents                     | Data per language (train / eval) |
| ------------------------ | ---------------- | --------------------------------------- | --------------------------- | -------------------------------- |
| `reservation_management` | 4                | `en`, `fr` (`ar` data kept, not served) | 10 + `none`                 | ~440–460 / 221                   |
| `complaint_management`   | 1                | `en`                                    | `complaint.submit` + `none` | 220 / 50                         |
| `job_description`        | 1                | `en`, `fr`                              | `job.posting` + `none`      | 5,686 / 1,421 (en), 302 / 76 (fr) |

## 4. Constraints

There are two levels, and slot constraints may only **tighten** entity constraints.

| Type        | Allowed keys                                                                   |
| ----------- | ------------------------------------------------------------------------------ |
| `number`    | `min`, `max`, `integer`                                                        |
| `date`      | `not_before`, `not_after` (literal date or `reference_date`), `max_days_ahead` |
| `time`      | `between: [from, to]`, `step_minutes`                                          |
| `phone`     | `default_region`, `allowed_regions`                                            |
| `reference` | `pattern`                                                                      |
| `rating`    | `scales`                                                                       |
| `person`    | `min_tokens`, `max_tokens`, `max_length`                                       |
| `text`      | `min_length`, `max_length`                                                     |
| `status`    | (allowed values come from the entity definition)                               |

- **Entity constraints** describe what the entity can ever be. A candidate that breaks one is never chosen (`invalid`).
- **Slot constraints** are business rules for one intent. Breaking one keeps the value with `needs_confirmation`.
- Relative constraints use `reference_date` (the request's `reference_time` in its timezone), never the server clock.

```yaml
entities:
  - name: party_size
    type: number
    constraints: { min: 1, max: 50, integer: true }
slots:
  reservation.create:
    - name: party_size
      accepted_entities: [party_size]
      required: true
      constraints: { max: 20 } # 25 people → needs_confirmation
  feedback.submit:
    - name: booking_date
      accepted_entities: [booking_date]
      constraints: { not_after: reference_date }
```

## 5. Runtime: one process, many models

```text
uvicorn app.server:app
 └─ lifespan (app.server)
     ├─ SQLAlchemy engine (lazy: startup never needs Postgres up)
     ├─ httpx.Client for Duckling (shared)
     ├─ language services: FastText detector + spaCy processors   → app.state
     ├─ ModelStore: every use case under USE_CASES_DIR             → app.state.model_store
     ├─ ReadinessService: Postgres + Duckling live, model loading static
     └─ TrainingJobs: training worker + evaluation worker          → app.state.training_jobs
         └─ recover_interrupted(): fail stopped training, re-queue unfinished evaluations
```

- **Routes are sync** (`def`), so FastText, spaCy and scikit-learn run in FastAPI's thread pool, off the event loop.
- **A failed model is reported, never fatal.** A language model or use case that fails to load is recorded and reported by `/ready`; endpoints that need it return `503`.
- **`/ready`** runs `SELECT 1` and a Duckling probe concurrently under a 3 s deadline, and merges the static load results (`language:*`, `inference:<use_case>`). Errors report the exception class only, never URLs or credentials.

### Model references and the model store

A model is addressed Docker-style as **`<use_case>[:<version>]`** (`app.inference.reference`). A bare name means `<use_case>:latest`; `latest` is reserved (training refuses it as a version) and resolves to the use case's **active version**.

`app.inference.store.ModelStore` keys engines by `(use_case, version)`:

1. **Discovery** (`scan_models`): a version is servable if it is a package under `PACKAGES_DIR/<use_case>/<version>/` with a `manifest.json`, or an artifact directory under `ARTIFACTS_DIR/<use_case>/<version>/` whose `training.json` declares languages that have both `classifiers/<lang>/intent.joblib` and `slots/<lang>/model/`. A package wins over artifacts of the same version.
2. **Active version** (`resolve_active_version`): the `MODEL_VERSIONS` pin → the active registry deployment in Postgres (if that version is servable) → the newest package → the artifact version covering the most languages, newest first.
3. **Loading:** active versions load at startup and are never evicted. Other versions load on first request; at most `MAX_LOADED_VERSIONS` of them stay in memory (LRU). Packages are checksum-verified on load.
4. **Refresh:** after a training job succeeds, only that use case is rescanned (`refresh_use_case`), so the new version is served without a restart.

**Thresholds at inference** come from `def.yaml`. A **package** overrides them with the calibrated values in its `metadata.json` (`recommended_thresholds` from evaluation); an artifact version uses the ontology's thresholds.

## 6. Training, evaluation & model lifecycle

```text
 POST /v1/training                    TrainingJobs (app.training.jobs)
   │ plan_training (sync, under a file lock)
   │   validate use case + datasets · fingerprint inputs · pick version
   │   unchanged fingerprint → reuse version or running job (reused: true)
   ▼ 202 {model, status_url}
 ── training worker (1 thread) ─────────────────────────────────────────
   queued → training ─┬─ execute_training: classifiers, then slots (Duckling),
                      │  in a staging dir, then an atomic rename into
                      │  ARTIFACTS_DIR/<use_case>/<version>/   → succeeded
                      └─ any error → failed (evaluation: skipped)
   on success: refresh the ModelStore (served now), queue the evaluation
 ── evaluation worker (1 thread) ───────────────────────────────────────
   evaluation: pending → running → succeeded | failed
   evaluate_version: each trained language's eval.yaml, with calibration
   → <version>/evaluation.json  (read by GET /v1/metrics)
```

- **Fingerprint** (`app.artifacts.training_fingerprint`): SHA-256 over the bytes of `def.yaml` and the selected languages' `train.yaml`. Eval data is deliberately excluded, so editing eval sets never creates a version.
- **Versions** are chosen at submit time: requested, or generated as a sortable UTC timestamp (`20261202T134501123456Z`). A requested version already bound to different inputs → `409`.
- **Concurrency:** one training worker per process, and a file lock (`ARTIFACTS_DIR/.training.lock`) serializes training across processes (API and CLI). Evaluation runs on its own worker, so a slow evaluation never delays the next training.
- **Job records** are JSON files at `ARTIFACTS_DIR/.jobs/<use_case>/<version>.json`, written atomically (temp file + `os.replace`). They survive restarts and are shared by every process using the same artifacts directory. Versions trained without a job (CLI, older releases) report a synthesized `succeeded` record.
- **Restart recovery:** training left `queued`/`training` is marked `failed` (`interrupted`); trained versions whose evaluation was `pending`/`running` stay `succeeded` and their evaluation is queued again.

### Storage layout

```text
uses_cases/<use_case>/                     the registry (committed)
  def.yaml
  <lang>/train.yaml, <lang>/eval.yaml
artifacts/                                 ARTIFACTS_DIR (git-ignored)
  .training.lock
  .jobs/<use_case>/<version>.json          job records
  <use_case>/<version>/
    training.json                          manifest: languages, fingerprint, input checksums, created_at
    evaluation.json                        {model, evaluated_at, report}
    classifiers/<lang>/intent.joblib
                       policy_topic.joblib, feedback_rating.joblib
                       metrics.json
    slots/<lang>/model/                    spaCy pipeline (spancat)
    slots/<lang>/metrics.json
packages/                                  PACKAGES_DIR: immutable packages
  <use_case>/<version>/
    manifest.json                          SHA-256 + size of every file
    ontology.json, preprocessing.json, extraction-rules.json, metadata.json, evaluation.json
    intent-model/<lang>/*.joblib
    slot-model/<lang>/model/
```

### Packages and the registry

- `python -m app.packaging build --version <v>` copies a complete artifact version into an immutable package with a checksum manifest; it refuses to overwrite. `verify` re-checks every file.
- `python -m app.registry register | publish | rollback | list` records packages in Postgres (`model_versions`, `model_artifacts`) and moves the active deployment (`deployments`, with `previous_deployment_id` for rollback). The active deployment is the second step of active-version resolution.
- Dataset files are versioned separately: `python -m app.datasets register` records each file's version and SHA-256 (`datasets`, `dataset_versions`, insert-only).

## 7. Evaluation

`app.evaluation.end_to_end.evaluate_all` runs per language on `eval.yaml`, using each example's fixed `reference_time` and timezone:

| Report key    | Measured                                                                                                                      |
| ------------- | ----------------------------------------------------------------------------------------------------------------------------- |
| `intent`      | accuracy, macro F1, per-intent precision / recall, `none` handling                                                            |
| `intent_base` | the same on **base sentences** only (eval sets contain wrapped variants of the same sentence)                                 |
| `labels`      | `policy_topic` and `feedback_rating` accuracy                                                                                 |
| `slots_span`  | per slot: exact span match (slot + start + end) precision / recall / F1                                                       |
| `slots_value` | per slot: normalized-value match, separately from span boundaries                                                             |
| `calibration` | threshold sweeps (0.20–0.90, step 0.05): intent threshold maximizing macro F1 (ties: fewest false rejections), slot threshold |

The top level carries `recommended_thresholds` (the mean of the per-language calibrated values). Layer 1–2 recall per type is measured separately by `python -m app.evaluation.entities`. Spans use zero-based Unicode code-point offsets with an exclusive `end`.

## 8. Code layout

```text
src/app/
  app.py, server.py        entry point; FastAPI factory + lifespan
  routes.py, readiness.py  /health, /ready and dependency checks
  language_services.py     loads FastText + spaCy at startup
  api/                     /v1 routers (v1.py, training.py, studio.py), HTTP schemas, OpenAPI metadata (docs.py)
  core/                    contracts/, interfaces.py (Protocols), exceptions.py
  language/                detection/, processing/ (normalization, tokenization), capabilities
  extraction/              duckling/, patterns/, dictionary/, candidates, aggregation, constraints
  classification/          TF-IDF + LogReg model, sentence-encoder classifier, intent decision, rating, training CLI
  documents/               document use cases: dataset contract, line segmenter, dictionary matcher, keyword rules
  slots/                   spancat tagger, resolution, training CLI
  evaluation/              end-to-end report, calibration, precision-first thresholds, entity scorecard
  inference/               engine (layers 0–5), model references, model store
  training/                service (plan + execute), jobs (async workers, records)
  packaging/               immutable packages
  registry/                model registry: register, publish, rollback
  datasets/                validation, reports, dataset version registry
  use_cases/               ontology loader, use-case catalog
  persistence/             SQLAlchemy engine, ORM models
  artifacts.py             artifact paths, fingerprints, manifests, metrics
src/settings/              pydantic-settings configuration
ui/                        Studio UI (Vite + React)
```

### Studio UI

`ui/` is a Vite + React app (base path `/ui/`) with Data, Config and Models views over the read-only Studio endpoints (`app/api/studio.py`). In development the Vite server on port 5173 proxies `/v1`, `/health` and `/ready` to the API on port 3000. In production the Docker image builds it in a Node stage and `app/ui.py` (`mount_ui`) serves `ui_dist_dir` (default `ui/dist`) at `/ui` with an SPA fallback (missing `/ui/assets/*` return `404`) and redirects `GET /` to `/ui/`. The mount is skipped when `ui/dist/index.html` does not exist.

The shell (`features/use-case/UseCaseShell.tsx`) is a full-viewport grid: a top bar, then the view. `App.tsx` loads the Data, Config and Models views with `React.lazy`, inside a `Suspense` fallback and an `ErrorBoundary` reset on navigation, so Recharts ships only in the Models chunk (`ui/scripts/check-bundle.mjs` guards the entry chunk). Each view lays out its panels with `components/SplitPane.tsx` (resizable, collapsible, sizes in `localStorage` under `studio.split.<view>`).

The Data view pages and filters utterances on the server. `app/api/dataset_index.py` parses and validates a dataset file once (`load_dataset_index`, an in-process LRU of 16 keyed by the dataset path, `mtime_ns` and size plus those of `def.yaml`), then `query_dataset` answers each request: filters combined with AND, the page in file order, and facet counts computed over every filter except their own dimension. The UI keeps the filter state in the URL (`useDataUrlState`), shows the previous page while the next loads (`keepPreviousData`) and prefetches the next page.

## 9. Known limitations

- **Label wiring is use-case specific.** The engine attaches `policy_topic` only for `policy.inquiry` and `feedback_rating` only for `feedback.submit`, and the classification trainer looks for those label names. Other use cases get no message labels until this is driven by the ontology.
- **Document use cases train labels only.** Span entities, list slots and normalized objects are later steps of the document trainer design; segment classifiers are not trained (no segment annotations), and `none` is not detected when the data has a single intent.
- **Calibrated thresholds apply to packages only.** Artifact versions (what `POST /v1/training` produces) are served with the `def.yaml` thresholds; build a package to serve calibrated ones.
- **Workers are per process.** Several API processes sharing one artifacts directory share job records and the training lock, but each runs its own workers.
- **`ar`** has datasets but no language support (detection only).
