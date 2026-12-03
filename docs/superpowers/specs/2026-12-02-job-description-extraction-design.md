# Job description extraction and document-level classification

> **Status (2026-12-03):** the generic parts are delivered (ROADMAP Phase 10: `def.yaml` document keys, `app.documents`, the encoder classifier, precision-first thresholds). Two decisions changed: the engine stays use-case agnostic, so the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`; and `job_description` follows the same structure as the other use cases, with `en/train.yaml` / `en/eval.yaml` in the standard dataset format built by the owner's export scripts, not by an engine command. The 70/24 split, the job scorecard and the targets below were measured on 24 postings with auto-labelled gold and are not a reliable basis.

Status: draft for review · 2026-12-02 · English only

## Intent

The engine works on short messages (reservations: 15 words on average). It fails on long, free
text: `complaint_management` slots score 0.27 micro-F1 and 16% end-to-end value accuracy. A
job description is ~600 words (median of `jobs/en/cases/`, max 1,542) and its expected output
is mostly not spans at all. We want:

1. **Job description extraction that works**: produce the structure in
   `jobs/en/cases/*.json → expected` from `title` + `description`.
2. **A reusable mechanism**, not a job-only fork: a use case declares document labels, segment
   labels and dictionaries in its `def.yaml`, and the same trainers, evaluation and inference
   path serve it. Complaints and reservations can adopt it later.
3. **A strong, trainable classifier**: a pretrained sentence encoder fine-tuned on our own
   data, replacing TF-IDF + logistic regression where it is too weak.

**Consumer:** the output feeds an ingestion pipeline that stores it without a human
checking it. **A missing value is better than a wrong one.** Every component abstains
rather than guesses (see *Precision first*).

## Why the current pipeline cannot do this

- The spaCy span tagger proposes 1–16 token spans (`MAX_SPAN_TOKENS`, `slots/tagger.py`).
  92 of 107 complaint `feedback` spans are longer, so their recall is 0 by construction. On a
  600-word document the number of candidates explodes and nearly all are negatives.
- The tagger's encoder sees one token each side (`window_size=1`) with static vectors.
- The jobs data labels *values*, not offsets ("requirement `nodejs`, must"), so the current
  span-annotated training cannot use it directly.
- Message labels exist in the ontology (`LabelDefinition`) but only two are trainable, with
  names and gating intents hard-coded (`policy_topic`, `feedback_rating` in
  `classification/training.py` and `inference/engine.py`).

## What the data gives us (measured)

| Source | Content |
|---|---|
| `jobs/en/cases/` | 94 postings with full expected output |
| `jobs/en/cases.json` | 150 LinkedIn posts with a `hiring` verdict and roles |

- `requirements`: 783 items, 89 distinct codes, 23% with no code; `kind` = main 188 / must 369 /
  nice 226; 47 postings use OR-groups. **774/783 requirement texts occur verbatim** in the text.
- `roleKind`: 19 values, `fullstack_engineer` 39, 11 values with a single example.
- `seniority`: senior 41, unstated 37, mid 7, staff 5, junior 3, lead 1.
- `openings`: arrangements remote 57 / unstated 31 / hybrid 14 / onsite 3; places country 42,
  city 42, region 10, worldwide 9; `placeStrictness` label 36 / unstated 25 / limit 25 / mention 15.
- `yearsRequired` set in 55, `salary` in 34, `requiredLanguages` in 27, `contractMonths` in 3,
  `sponsorship` non-`unstated` in 3, `junkFlags` always empty.
- 3,836 non-empty lines across the 94 postings: the training unit for segment classification.

## Goals, non-goals, anti-goals

**Goals**
- Extract every field of the `expected` schema for English postings, scored field by field
  against held-out cases.
- One generic layer: segmenter, segment classifier, document-label classifiers, dictionary
  matcher, rule extractors, configured from `def.yaml`.
- Training and serving through the existing paths: `POST /v1/training`, versioned artifacts,
  `/v1/parse`, evaluation, Studio.

**Non-goals (this design)**
- French and Arabic. The encoder is swappable; the contracts carry no English assumption.
- Learned span tagging of long documents (phase 2: ModernBERT token tagger).
- Requirements with no known skill code (23% of gold items). Phase 1 emits only dictionary
  skills; uncoded ones are left out, not guessed. They are excluded from the phase 1 targets
  and reported separately as "out of scope" recall.
- Migrating `reservation_management` / `complaint_management` to the new layer (later phase).
- LLMs or generated text. Every value is copied from the text or chosen from a fixed list.

**Anti-goals** (failure even if it "works")
- A jobs-only code path with job field names in the engine.
- Scores reported only on the training postings, or on a split where near-duplicate postings
  sit on both sides.
- A model that answers `fullstack_engineer` / `unstated` for everything and looks accurate.
  Report macro scores and per-class support next to accuracy.

## Approaches

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Pretrained English sentence encoder (`BAAI/bge-small-en-v1.5`), few-shot contrastive fine-tune (SetFit method) + classification head, for document and segment labels; dictionaries and rules for values | Strong with 8–16 examples per class, CPU training in minutes; adds torch (~1 GB image); does not tag spans itself | **Chosen** |
| B | One fine-tuned transformer (ModernBERT, 8k context) with document, segment and token heads | Highest ceiling, learns spans; needs GPU and hundreds of offset-annotated postings | Phase 2, behind the same interfaces |
| C | GLiNER / GLiClass prompted by label names | Quick start; quality depends on label wording, less control over training/eval | Rejected |
| — | Stronger TF-IDF | The model already failing here | Rejected (kept only as an evaluation baseline) |

## Design

### Pipeline (per document)

```
title + description
  │
  ├─ 1. normalize + segment ──────────► segments: heading / bullet / paragraph lines,
  │                                      each with its section heading and char offsets
  ├─ 2. segment classifier (encoder) ─► segment label per line
  │                                      (about, responsibilities, req_main, req_must,
  │                                       req_nice, benefits, location, compensation,
  │                                       apply, noise)
  ├─ 3. document classifiers (encoder) ► labels: role_kind, seniority, sponsorship,
  │       input = title + selected       intent (hiring / none)
  │       segment labels
  ├─ 4. dictionary matcher ───────────► skills (code + matched text), places
  │       (PhraseMatcher + rapidfuzz)
  ├─ 5. rule extractors (regex/Duckling)► years, salary, contract months, languages,
  │                                      arrangements, OR-groups
  └─ 6. assembler (declarative) ──────► list slots: requirements[], openings[];
         uses segment labels as context   scalar slots: years_required, salary, …
```

Step 6 is where the segment label pays off: a skill matched inside a `req_nice` line gets
`kind: nice`; a "5+ years of X" in that same line sets that requirement's `years`; an
"AWS, GCP or Azure" list in one line becomes a group with `min: 1`; a place in a `location`
line next to "hybrid" becomes one opening.

### Precision first

Because a wrong value is worse than a missing one, for the ingestion pipeline:
- Every classifier (document labels, segment labels, intent) has a confidence threshold.
  Each threshold is calibrated on cross-validation for a target precision, not for accuracy.
  Below the threshold, a document label falls back to its `unstated` / null value, and a
  segment falls back to `unknown`.
- A skill found on an `unknown` segment is still emitted, but with `kind: null`, never with a
  guessed kind.
- The dictionary matches aliases exactly (after case, punctuation and whitespace
  normalization). Fuzzy matching is off by default. An alias that is also a common word
  ("Go", "Rust", "Swift", "React") must match in a `req_*` segment, or with a context
  pattern declared in the dictionary.
- Rule extractors fire only on unambiguous patterns. A salary without a currency or period
  is dropped, not completed.
- Every emitted value keeps its source span(s) and a confidence, so the pipeline can apply
  a stricter cut-off.
- The scorecard leads with precision per field, then recall, then F1.

### Generic ontology additions (`def.yaml`)

```yaml
input_fields: [title]              # optional fields besides `text`, sent in the request
intents:
  - name: job.posting              # vs built-in `none` (trained from cases.json verdicts)
segments:
  splitter: lines                  # lines | sentences
  labels: [about, responsibilities, req_main, req_must, req_nice,
           benefits, location, compensation, apply, noise]
labels:                            # existing LabelDefinition, now trainable generically
  - name: role_kind
    allowed_values: [...]
    applies_to: [job.posting]      # replaces the hard-coded intent gating
    input: {fields: [title], segments: [responsibilities, req_main, req_must]}
    rules: dictionaries/role_kind_title.yaml   # optional keyword rules, run first
dictionaries:
  skills:  {file: dictionaries/skills.yaml}    # code -> aliases
  places:  {file: dictionaries/places.yaml}    # city/region/country -> code
slots:
  job.posting:
    - name: requirements
      list: true
      from: {dictionary: skills}
      attributes:
        kind:  {segment_label: {req_main: main, req_must: must, req_nice: nice}}
        years: {rule: years_near}
        group: {rule: or_list}
    - name: years_required
      from: {rule: years_min}
    ...
```

The exact keys are the builder's to settle. The principles are fixed:
- Nothing job-specific in engine code. Field names, label sets, dictionaries and the
  assembly mapping all live in the use case folder.
- `policy_topic` and `feedback_rating` move onto this mechanism. Their hard-coded paths are
  removed once reservation is retrained on it (later phase).
- Rules (title keywords for `role_kind` / `seniority`) run before the classifier and win when
  they fire. This handles the 11 single-example role values.

### The classifier (`app.classification.encoder`)

- `EncoderClassifier` with the same surface as `TextClassifier` (`fit`, `predict_proba`,
  `save`, `load`, `labels`), so `IntentClassifier` and the label paths can use either.
- Base: `BAAI/bge-small-en-v1.5` (33M params, 384-dim). Fine-tuned with the SetFit method:
  contrastive pairs on the sentence encoder, then a logistic-regression head on the tuned
  embeddings.
- Long inputs: a document label is predicted from the title + the segments named in
  `input.segments`, truncated to 512 tokens. If that is still too long, embed segments and
  mean-pool them.
- Artifacts: `artifacts/<uc>/<version>/classifiers/en/<task>/` holds the tuned encoder (or a
  reference to the base plus tuned weights), the head, `labels.json` and `metrics.json`.
- The encoder base is downloaded at image build time and pinned by revision. No network
  access at inference.
- Seeds are fixed, and training is CPU-only by default, with a GPU used when present.

### Dataset format and preparation (`uses_cases/job_description/en/`)

A new document dataset kind, still `train.yaml` / `eval.yaml`:

```yaml
dataset: {name: job_description_train, version: '1.0', language: en, kind: document, ...}
  examples:
  - id: '953'
    title: Senior Node.js Developer (Poland)
    text: |-
      ...
    intent: job.posting
    labels: {role_kind: backend_engineer, seniority: senior, sponsorship: unstated}
    segments: [{start: 0, end: 9, label: about}, ...]
    entities: [{type: skills, start: 812, end: 819, value: Node.js, normalized: nodejs}, ...]
    expected: {...}     # the original case output, kept as the end-to-end gold
```

Preparation is a CLI (`python -m app.datasets prepare-jobs`):
1. Copy `expected` and the document labels verbatim.
2. Find each requirement's text in the posting to get offsets (774/783 align). Report the
   9 that don't for manual fixing.
3. Pre-label segments: a line holding a requirement takes `req_<kind>`; other lines get a
   label from heading keywords (Benefits, What you'll do…), else `about`. Every pre-label
   is marked `source: auto`.
4. Seed `dictionaries/skills.yaml` from the 89 codes and their observed texts.
5. Review the auto labels in Studio (segment view) before the dataset version is frozen.

`cases.json` (150 posts) feeds the `job.posting` vs `none` intent only.

### Splits and evaluation

- Fixed held-out eval: 24 postings, stratified by `role_kind` group and `seniority`.
  Near-duplicate postings are grouped by title + first-paragraph similarity and kept on one
  side of the split.
- 5-fold cross-validation over the 70 training postings, for model selection only.
- Field-level scorecard (`app.evaluation.documents`):
  - labels: accuracy, macro-F1, per-class support;
  - requirements: code F1 (coded items), text F1 (uncoded), `kind` accuracy on matched
    items, group exact match;
  - openings: arrangement F1, place F1 (kind + code), strictness accuracy;
  - scalars: exact match for years / salary (min, max, currency, period) / contract months /
    languages;
  - segment classifier: per-label F1 on reviewed lines.
- Every report shows the TF-IDF baseline next to the encoder.

### Inference contract

- `InferenceRequest` gains an optional `fields: {title: ...}`, validated against
  `input_fields`.
- The response keeps `intent`, `labels` and `slots`. A list slot's `value` is a list of
  objects, each with its attributes and the source span(s). `segments` is returned when
  `options.include_segments` is set.
- A job-schema adapter turns the response into the `cases` JSON shape, for evaluation and
  for consumers who want that exact shape.

## Roadmap

| Phase | Deliverable | Done when |
|---|---|---|
| J0 | Dataset prep CLI, `job_description` use case folder, seeded skills dictionary, 70/24 split | `datasets validate` passes; alignment report lists the unaligned items |
| J1 | Field-level scorecard + job adapter + TF-IDF baseline for every field | Baseline numbers recorded in `metrics.json` |
| J2 | Generic ontology: `segments`, trainable `labels` with `applies_to` / `input` / `rules`, `input_fields` | Contracts and loader tests; no job names in engine code |
| J3 | `EncoderClassifier` (bge-small + SetFit method), wired into training, artifacts, model store | Beats the baseline on segment labels and seniority on eval |
| J4 | Segmenter + segment classifier + dictionary matcher + rule extractors + assembler | Full `expected` produced; scorecard per field |
| J5 | `/v1/parse` list slots, `fields`, segments; `POST /v1/training` for document use cases | API tests with real artifacts |
| J6 | Studio: segment review / annotation view, document scorecard | Auto labels reviewable; dataset frozen as v1.0 |
| J7 | Retrain complaint (`feedback` as segment, `complaint_type` as label) and reservation labels on the new layer; remove hard-coded label paths | Complaint scores up; reservation unchanged or better |
| P2 | ModernBERT token tagger for uncoded requirements and places | Uncoded requirement text F1 up, on more annotated data |

Proposed targets on the held-out 24, to revise after J1. Precision is the gate; recall is a
floor so that abstaining on everything doesn't pass.

| Field | Precision | Recall floor |
|---|---|---|
| requirement codes (coded gold items only) | ≥ 0.95 | ≥ 0.75 |
| requirement `kind` (on emitted, non-null kinds) | ≥ 0.90 | — |
| seniority, role_kind (on emitted, non-abstained values) | ≥ 0.90 | ≥ 0.60 coverage |
| arrangements, places | ≥ 0.90 | ≥ 0.70 |
| years / salary / contract months | ≥ 0.95 | ≥ 0.70 |

## Constraints

- English only. Python 3.12, existing stack (FastAPI, spaCy, scikit-learn, Duckling).
- New dependencies: `torch` (CPU wheel), `sentence-transformers`, and `setfit` if its current
  release supports our versions; otherwise implement the two-step method on
  `sentence-transformers` directly.
- Extractive only, no LLMs.
- Docker image growth is accepted (~1 GB).

## Left to the builder

- Exact `def.yaml` keys and the assembler's mapping syntax, within the principles above.
- Segment splitting details (bullets, inline headings, the long hashtag lines in LinkedIn posts).
- Contrastive pair counts, epochs and head choice, settled by cross-validation.
- The place gazetteer source (curated YAML vs a library), as long as it ships offline.

## Decisions recorded

- Consumer: ingestion pipeline; missing beats wrong (user, 2026-12-02).
- Uncoded requirements are out of scope for phase 1 (user, 2026-12-02).
- English only; approach A (user).
- My calls: 70/24 split with near-duplicate grouping; title rules before the classifier
  for role/seniority; exact alias matching with fuzzy off; the targets above.
