# Architecture

Pre-Processor is a trainable, **extractive** NLU engine inspired by Botpress V12's intent and slot extraction. It takes one message and returns its language, its intent, and the intent's slots, each slot with a typed value, a confidence and a state. It is trained for one use case at a time, from annotated examples. It only extracts what that use case's ontology defines, and it extracts reliably only after training.

This document describes **how the system is built**. [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md) holds the detailed contracts and requirements, [`ROADMAP.md`](ROADMAP.md) the build order, and [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md) how training data is annotated.

---

## 1. Principles

| Principle | Meaning here |
|---|---|
| **Extractive only** | Every value is copied from the message or chosen from a fixed list. No generated or paraphrased text, and no LLMs. |
| **Slots are learned** | Which part of a message fills which slot is decided by a **trained model**, not by rules. Extractors such as Duckling supply clues and typed values, not answers. |
| **Layers with contracts** | Each layer has typed inputs and outputs (`app.core.contracts`) and its own tests. A layer never reaches into another layer's internals. |
| **Types drive extraction** | Every entity has a type (`number`, `date`, `time`, `phone`, `email`, `reference`, `status`, `rating`, `person`, `text`). The type decides which extractor supplies candidates, what a span covers, how the value is normalized, and which constraints apply. |
| **Nothing silently dropped** | A candidate that loses (an overlap, a constraint, low confidence) is kept with a reason, for diagnostics. |
| **Deterministic** | The same text, model version, configuration, `reference_time` and timezone always produce the same output. The server clock is never read. |
| **Stops at a structured result** | The engine does not reply to the user, keep conversation memory, or act on bookings. The calling system does that, using the slot states. |

## 2. The layers

```text
 message + reference_time + timezone (+ optional language)
   │
   ▼  0. LANGUAGE IDENTIFICATION & PREPROCESSING
   │      language policy → normalization (with offset map) → tokens → word features
   ▼  1. ENTITY RECOGNITION
   │      Duckling · patterns · dictionaries  →  candidates  →  overlap resolution
   ▼  2. ENTITY NORMALIZATION
   │      typed values per type · date/time parts · entity-level constraint checks
   ▼  3. INTENT CLASSIFICATION  (trained)
   │      intent + ranked candidates, or "none" (out of scope)
   ▼  4. SLOT TAGGING  (trained)
   │      sequence tagger labels word spans with slot names, with confidences
   ▼  5. SLOT RESOLUTION & STATES
   │      span + overlapping typed entity → value · constraints · confidence rule · states
   ▼  structured response (intent, slots, labels, missing slots, diagnostics)
```

Layers 0–2 know nothing about intents or slots. Layers 3–5 read the use-case ontology.

### Layer 0: Language identification & preprocessing

- **Language policy:**
  1. If the caller passes `language`, use it.
  2. Otherwise detect with FastText (`lid.176.ftz`).
  3. If the language is unsupported, or detection confidence is below the use case's threshold, stop and return a clear "unsupported / uncertain language" result. The engine never falls back to guessing.
- **Supported languages:** `en`, `fr`. Support is per capability: a language can be detectable without being processable.
- **Normalization:**
  - Unicode NFC, whitespace and punctuation cleanup, a lowercased copy for matching.
  - Accents are kept.
  - The original text is never modified. An **offset map** turns every normalized position back into an original position.
- **Tokenization:** spaCy (`en`, `fr`). Each token carries its original offsets.
- **Word features:** a lowercase form, shape and word-vector cluster IDs (k-means over spaCy medium-model vectors), used by the trained models.

### Layer 1: Entity recognition

Extractors run independently on the processed text, and each returns typed **candidates** with original offsets and provenance.

| Extractor | Types | Notes |
|---|---|---|
| **Duckling** (HTTP service) | `number`, and `time` (which normalization splits into `date` and `time`) | Only the needed dimensions, per locale. The reference time and timezone are always passed. |
| **Patterns** (regex) | `reference`, `email`, `phone`, `rating` | Phones are validated and formatted with `phonenumbers`. `rating` covers "4/5", "5 stars", "5 étoiles", "10/10". |
| **Dictionaries** | `status` (and future list entities) | EN/FR surface forms map to canonical values. Exact, normalized and fuzzy (RapidFuzz) matching. |

There is no extractor for `person` or `text`. These are found only by the slot tagger (Botpress's `any` type).

**Overlap resolution:**
- Duplicates are merged.
- Conflicting overlaps are resolved by configurable precedence, e.g. a `reference` pattern beats Duckling's `number` inside `BK-2026-1042`.
- Losing candidates stay attached, with a reason.

### Layer 2: Entity normalization

Every candidate gets a typed value:

| Type | Normalized value |
|---|---|
| `number` | int (or decimal where allowed) |
| `date` | `YYYY-MM-DD` |
| `time` | `HH:MM` 24h, with grain; ranges give `{from, to}` |
| `phone` | E.164 |
| `email` | lowercase |
| `reference` | uppercase |
| `status` | canonical value |
| `rating` | `{value, scale}` |
| `person`, `text` | the exact text |

- A Duckling datetime becomes **date and time parts** that both point back to its span. A `date` slot takes the date part and a `time` slot takes the time part.
- **Entity-level constraints** (section 4) are checked here, and each candidate records whether it fits them. That flag is also an input for the slot tagger.

### Layer 3: Intent classification (trained)

- **Baseline:** TF-IDF (word and character n-grams) with Logistic Regression, **one model per language**.
- **Output:** a ranked list of candidates with scores.
- **A `none` intent,** trained on out-of-scope examples, plus a score threshold: messages that fit no intent are rejected instead of being forced into one.
- **Message-level labels** that aren't spans (`policy_topic`, `modification_field`) get small text classifiers trained the same way. `modification_field` may instead be derived from the slots that received `previous` / `new` values.

### Layer 4: Slot tagging (trained)

**Approach: one shared CRF per language**, using `python-crfsuite`. The tagger labels each token `B-<slot>`, `I-<slot>` or `O`. The labels are the slot names from the ontology, including role slots such as `previous_value` / `new_value`. The predicted intent is an input, and afterwards only slots defined for that intent are kept.

Inputs per token, as in Botpress:
- the token, its lowercase form, prefixes and suffixes, shape (capitalization, digits)
- the neighbouring tokens (±2)
- the entity types overlapping the token, and whether those entities fit each slot's constraints
- word-vector cluster IDs
- the predicted intent

Why one shared model rather than one per intent: slots such as `booking_date`, `customer_name` and `phone` appear under many intents, so a shared model learns each of them from all their examples (about 7× more data per common slot at the current dataset size). A per-intent tagger (Botpress's exact layout) remains a benchmark to run on the same eval sets (see [`TECHNICAL_SPECS.md`](TECHNICAL_SPECS.md) §15).

**Confidence:** a slot candidate's confidence is the tagger's marginal probability, averaged over the span's tokens.

### Layer 5: Slot resolution & states

For each slot defined for the predicted intent:

1. Collect the tagged span candidates, ranked by confidence.
2. **Resolve each candidate's value.** A typed slot takes the normalized value of the overlapping entity of a compatible type. A `text` or `person` slot takes the exact span text.
3. **Pick the value:** the **highest-confidence candidate that satisfies the constraints and is at or above the confidence threshold** (configured per use case).
4. **Set the state:**

| Situation | `value` | `status` |
|---|---|---|
| A candidate qualifies | its value | `filled` |
| It qualifies but breaks a per-intent **business** constraint (e.g. party of 25 when max is 20) | the value | `needs_confirmation` |
| Candidates exist, but every one breaks an **entity** constraint | `null` | `invalid` |
| Only candidates below the threshold, or none at all | `null` | `missing` if required, else `empty` |
| Two qualifying candidates with near-equal confidence | best value | `ambiguous` |

Every slot reports `confidence`, a `reason` when it isn't `filled`, and the `rejected` candidates (raw text, offsets, confidence, reason).

## 3. The ontology (domain configuration)

One YAML file per use case, e.g. `uses_cases/reservation_management/def.yaml`, declares:

- **intents**, including `none`
- **entities**: name, **type**, extractor hint, allowed values, **entity-level constraints**
- **labels**: message-level classifications with a fixed value list
- **slots per intent**: accepted entities, required flag, accepted roles, **slot-level (business) constraints**
- thresholds: language confidence, intent `none` threshold, slot confidence threshold

The loader validates all cross-references and rejects unknown constraint keys for each type.

## 4. Constraints (metadata)

There are two levels, and slot constraints may only **tighten** entity constraints.

| Type | Allowed keys |
|---|---|
| `number` | `min`, `max`, `integer` |
| `date` | `not_before`, `not_after` (literal date or `reference_date`), `max_days_ahead` |
| `time` | `between: [from, to]`, `step_minutes` |
| `phone` | `default_region`, `allowed_regions` |
| `reference` | `pattern` |
| `rating` | `scales` |
| `person` | `min_tokens`, `max_tokens`, `max_length` |
| `text` | `min_length`, `max_length` |
| `status` | (allowed values come from the entity definition) |

- **Entity constraints** describe what the entity can ever be. A candidate that breaks one is never chosen.
- **Slot constraints** are business rules for one intent. Breaking one keeps the value with `needs_confirmation`.
- Relative constraints use `reference_date`, never the server clock.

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
      constraints: { max: 20 }
  feedback.submit:
    - name: booking_date
      accepted_entities: [booking_date]
      constraints: { not_after: reference_date }
```

## 5. Training & model packages

| Model | Trained from |
|---|---|
| Intent classifier (per language) | example texts + intents, plus `none` examples |
| Label classifiers (per language) | example texts + labels |
| Slot tagger (per language) | example texts + span annotations, using layer 0–2 inputs |
| Word-vector clusters | spaCy medium-model vectors (k-means, fixed seed) |
| Language detection | pretrained FastText `lid.176.ftz` |

A training run produces an **immutable model package**: models, the ontology snapshot, the preprocessing and extractor configuration, evaluation results and checksums. Inference loads one published package, and a deployment can roll back to a previous one.

## 6. Evaluation

Evaluation runs per layer and end to end, on each language's eval set, using the dataset's fixed `reference_time` and timezone.

| Layer | Measured |
|---|---|
| 0 | language accuracy, and the share of messages rejected as unsupported or uncertain |
| 1–2 | per type: gold spans covered by a candidate of a compatible type; normalized-value accuracy |
| 3 | intent accuracy and **macro F1** per language, per-intent precision and recall, `none` handling |
| 4–5 | per slot: exact span match (type + start + end) and normalized-value match, reported separately; label accuracy |
| End to end | messages where intent and all slots are correct |

Spans use zero-based Unicode code-point offsets, with exclusive `end`.

## 7. Code layout (target)

```text
src/app/
  core/            contracts, interfaces, exceptions (exists)
  language/        detection, normalization + offset map, tokenization, word features
  extraction/      duckling/, patterns/, dictionary/, aggregation/
  normalization/   per-type normalizers, constraint checks
  intent/          features, classifier, none handling, label classifiers
  slots/           tagger features, CRF training/inference, resolution, states
  training/        dataset loading/validation, training pipelines, evaluation
  registry/        model packages, publication, rollback
  persistence/     database (exists)
  use_cases/       ontology loader (exists)
```

A directory is created only when its phase builds it.

Use-case data is registered in the repository filesystem under `uses_cases/<name>/`, where `<name>` must equal the `name:` declared in `def.yaml` (one identifier for training, evaluation and inference). Each directory contains `def.yaml` and one directory per language, with `train.yaml` and `eval.yaml` datasets in each language directory.

`GET /v1/use-cases` lists the use cases that can be trained. `POST /v1/training` is asynchronous: `app.training.service.plan_training` validates the request and fixes the version synchronously, the response is `202` with the model reference `<use_case>:<version>`, and `app.training.jobs.TrainingJobs` runs training on one background worker, then evaluates the version (`<version>/evaluation.json`). Progress is read from `GET /v1/training/{model}`; job records are JSON files under `artifacts/.jobs/`. It accepts an optional language (`all`, `en`, or `fr`) and model version. When the version is omitted, the service generates a timestamped version. Training inputs are fingerprinted from the use-case definition and selected train splits; an unchanged fingerprint reuses the prior version (or the running job) without retraining. Evaluation data alone does not create a new model version. `GET /v1/models/{model}/metrics` serves a version's evaluation and training metrics. Design: `docs/superpowers/specs/2026-12-02-async-training-and-model-metrics-design.md`.

Training artifacts are namespaced by use case and model version:

```text
artifacts/<use_case>/<model_version>/
  classifiers/<language>/
  slots/<language>/
```

The API publishes both model families together after training succeeds. Package building, evaluation, and inference resolve the same versioned directory.

Inference serves all registered use cases from one process. `app.inference.store.ModelStore` keys engines by `(use_case, version)`: each use case's active version is loaded at startup, other versions load on first request and are kept in a bounded LRU cache. `POST /v1/training` rescans only the trained use case, so new versions are served without a restart. Requests go to `POST /v1/parse?model=<use_case>[:<version>]`. Design: `docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md`.
