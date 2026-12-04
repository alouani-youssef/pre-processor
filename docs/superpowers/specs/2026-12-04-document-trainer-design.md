# Document trainer: labels, spans and normalized entities

Status: draft for review · 2026-12-04 · supersedes the J3–J5 rows of
`2026-12-02-job-description-extraction-design.md` where they disagree.

## Intent

`POST /v1/training` refuses document use cases with a 422 (`training/service.py`), so
`job_description` cannot be trained or served. The owner now has a real dataset in the
standard format (`uses_cases/job_description/{en,fr}/{train,eval}.yaml`) and wants a trained
version to fill **every label, every entity and every slot that `def.yaml` declares, with each
entity's full normalized object**. The result feeds an ingestion pipeline that stores it
without a human check: **a missing value is better than a wrong one.**

## What the data is (measured on `en/train.yaml`)

| | en train | en eval | fr train | fr eval |
|---|---|---|---|---|
| postings | 5,686 | 1,421 | 302 | 76 |

- Median posting is 623 words. Titles are inlined in `text` (`"title: …, description: …"`);
  the `title` field is empty everywhere.
- Intent: every example is `job.posting`. No `none` examples.
- **Segments: none.** No example carries `segments`.
- Document labels: the 7 labels are on every example, as `DocLabel` items in `entities`.
  Skewed: `sponsorship` yes 72 / no 296 / unstated 5,318; `engagement` has 4–6 examples for
  `eor`, `agency`, `per_task`; `role_kind` `ai_training` has 2.
- Entity spans: 52k. Median 1–3 words; 93 spans are longer than 16 tokens (84 of them
  `openings`). Normalized objects, by entity:

| entity | n | normalized shape | where each field can come from |
|---|---|---|---|
| technologies | 39,229 | `{code, kind, group, years}` | code: surface→code table (2,372 surface forms, 57 ambiguous; 24% have `code: null`); kind main/must/nice: context; group `g1…`/named: OR-lists in the line; years `{min,max}` (4%): a years span in the same line |
| openings | 4,757 | `{quote, places[{kind, name, cityId, countryCode, code}], arrangements[], placeStrictness, timezones[{label, fromUtc, toUtc}], decidedBy, confidence}` | quote: enclosing sentence; places: one object per place span sharing the quote, ids from a place table; arrangements, strictness: context; timezones: parsed from text; `decidedBy`/`confidence` are constants (`generator`/`sure`) in the data |
| work_authorization | 893 | `{sponsorship, requirements[{kind, place}]}` | sponsorship, requirement kind: context; place: place table / parse |
| years_required | 3,780 | `{min, max}` | parse |
| required_languages | 1,380 | `{lang, level}` | lang: parse/table; level fluent/working/native: context |
| salary | 2,387 | `{min, max, period, currency}` | parse |
| contract_months | 220 | integer | parse |

- Gold normalization has noise (e.g. `"10+ years"` → `min: 8`). It caps measurable
  precision; this project reports it and does not fix data.

## Goals, non-goals, anti-goals

**Goals**
- `POST /v1/training {"use_case": "job_description"}` trains a version for `en` and `fr`
  through the existing job, versioning, fingerprint and evaluation paths; the 422 guard goes.
- `/v1/parse` on that version returns: the 7 labels; every entity span; every slot, with list
  slots holding several values; each entity value's full normalized object.
- Every learned decision is calibrated to a precision target and abstains below it.
- A document scorecard per version: labels, spans, and each normalized field.

**Non-goals**
- Training a segment classifier (no segment data). The trainer supports it when a dataset
  has segments; nothing here depends on it.
- Detecting `none` (not a job posting): no negative examples. The intent is fixed while one
  intent has examples.
- Moving message use cases onto this path; any change to their behavior or responses.
- Studio screens for documents (a later project). Studio must keep working.
- Fixing dataset noise.

**Anti-goals** (failure even if it works)
- Any job name, field name or value in `src/app`. Everything job-specific is in
  `uses_cases/job_description/` (ontology, optional tables) or learned from its data.
- Generated text. Every value is copied from the text, parsed from it, chosen from a closed
  set learned from the data, or looked up in a table.
- A field that "scores well" by always emitting its majority value. Report coverage and
  per-class support next to precision.
- Scores measured on training data.

## Approaches

| | Approach | Trade-off | Decision |
|---|---|---|---|
| A | Line splitting; spaCy span tagger on lines; encoder classifier for document labels; per-entity normalization declared in `def.yaml` from five generic sources (parse, lookup, classify, structure, collect), each calibrated | Many small parts, each CPU-trainable, scorable and abstaining on its own; reuses tagger, encoder, `precision.py`, `rules.py` | **Chosen (owner, 2026-12-04)** |
| B | One fine-tuned multilingual transformer: token tagging plus a head per normalized field | Higher ceiling on context fields; needs a GPU and a new training stack; harder per-field calibration; lookups and parsers still needed | Later, behind the same interfaces |
| C | Seq2seq / LLM emitting the JSON | Violates extractive-only | Rejected |

## Design

### Pipeline per document

```
text (+ optional fields)
 ├ 1 split into lines          app.documents.segmentation (exists): heading / bullet / paragraph,
 │                             each with offsets and its heading
 ├ 2 document labels           encoder embeddings (frozen) + logistic head, CV threshold per label
 │                             at the precision target; optional keyword rules first (rules.py)
 ├ 3 spans                     spaCy span tagger per language, run on each line (≤ 16 tokens)
 ├ 4 normalize each span       per entity, per field, from the source declared in def.yaml
 ├ 5 collect                   spans that share one context become one value (e.g. places of a quote)
 └ 6 slots                     label slots as today; entity slots with `list: true` hold every value
```

### Ontology additions (`def.yaml`), all optional

Message use cases declare none of these and are unaffected.

```yaml
entities:
- name: salary
  type: text
  normalize:                       # the value's normalized object
    parse: money                   # whole object from a built-in parser
- name: technologies
  type: text
  normalize:
    fields:
      code:  {lookup: {}}                          # surface → value, learned from train
      kind:  {classify: {context: line}}
      group: {structure: or_list}
      years: {structure: {nearest: years_required, scope: line}}
- name: openings
  type: text
  normalize:
    collect: {by: sentence}                        # spans of one sentence → one value
    fields:
      quote:           {structure: sentence}
      places:          {each_span: {fields: {kind: {classify: {context: span}},
                                             name: {structure: span_text},
                                             cityId: {lookup: {}}, countryCode: {lookup: {}},
                                             code: {lookup: {}}}}}
      arrangements:    {classify: {context: sentence, multi: true}}
      placeStrictness: {classify: {context: sentence}}
      timezones:       {parse: utc_offsets}
      decidedBy:       {constant: generator}
      confidence:      {constant: sure}
slots:
  job.posting:
  - name: technologies
    accepted_entities: [technologies]
    list: true
precision_target: 0.90             # default for every label and learned field; overridable per field
```

The exact key names are the builder's, within these rules:
- **parse** names a built-in, language-aware parser: `money`, `years_range`, `months`,
  `language`, `utc_offsets`, `integer`. Parsers are generic, not job-specific. A parse that is
  not unambiguous returns null (e.g. salary without currency).
- **lookup** maps the normalized span text to a value, built from training annotations; a
  surface form whose training values disagree is kept only if one value reaches the precision
  target. An optional table file in the use case folder (e.g. a place gazetteer with
  `cityId`s) overrides and extends it. Unknown surface → null. A gold `null` (24% of
  technology codes) is a legitimate value: the lookup learns it.
- **classify** trains a small classifier (encoder embeddings + logistic head) from the
  dataset's own normalized values for that field. Context is `span`, `line` (the line plus
  its heading), `sentence`, or `document`. Calibrated like labels; abstains to null.
  `multi: true` is a multi-label field (a list).
- **structure** derives from layout: the span text, the enclosing sentence, OR-lists within a
  line (`group` ids are assigned per document, `g1…` in order), the nearest span of another
  entity within a scope.
- **constant** emits a fixed value.
- **collect** merges several spans into one value. Field paths nested under `each_span`
  produce one list item per span.
- The loader validates every reference (entity names, parser names, table files inside the
  folder) like it already does for `rules` and `dictionaries`.

### Contracts

- `SlotDefinition.list: bool = False`. A list slot's `SlotValue.value` is a list of items
  `{value, normalized, start, end, confidence}`; `status` is `filled` when the list is
  non-empty. Single-value slots are unchanged.
- An entity with `normalize` carries the object in its existing `normalized` field. Each
  learned field can be null (abstained); the object also carries per-field confidences under
  a metadata key the builder chooses, so the pipeline can apply a stricter cut-off.
- `InferenceRequest` gains optional `fields: {name: text}`, validated against
  `input_fields` (spec J2 contract; unused by this dataset, which inlines the title).

### Training (`POST /v1/training`)

- `plan_training` no longer rejects document use cases. `_validate_datasets` loads document
  datasets with `load_document_dataset` and checks labels, entity types and normalized
  values against `def.yaml`.
- `execute_training` branches on `use_case.is_document` to a document trainer (a new module,
  CLI like the message trainers), writing into the same staging/atomic-rename flow and
  manifest:
  - `classifiers/<lang>/labels/<label>/` — encoder head + threshold per label;
  - `classifiers/<lang>/segments/` — only if the dataset has segments;
  - `slots/<lang>/` — span tagger trained on lines: each annotated line is a doc, gold spans
    projected to line offsets; spans that cross a line break are dropped and counted;
    unannotated lines are sampled as negatives (rate set by the builder);
  - `normalizers/<lang>/<entity>/` — lookup tables, field classifiers, thresholds;
  - `metrics.json` per part (CV precision, coverage, support).
- Intent: if fewer than two intents have examples, no intent classifier is trained and the
  response's intent is the single intent with confidence 1.0; the manifest records it.
- Encoders per language: `en` keeps `bge-small-en-v1.5`; `fr` uses a small multilingual
  encoder (`intfloat/multilingual-e5-small`). Both downloaded by the existing download
  command, pinned by revision, never fetched at runtime. Encoder choice is a settings map,
  not a use-case key.
- Embeddings are frozen (no SetFit fine-tuning) at this data size. Line and document
  embeddings are computed once per training run and shared by every label and field
  classifier and their CV folds.
- Budget: no fixed limit (owner, 2026-12-04). Every part trains on the full data; each
  part's wall-clock time is recorded in `metrics.json` so slow parts are visible.
- Lookup tables are learned from training annotations. The optional table files in the use
  case folder (e.g. a city table with `cityId`s, the technology code list exported from the
  owner's database by a script in `scripts/`) extend them without engine changes; until they
  exist, unseen surfaces get null and the scorecard reports how often.

### Evaluation

`evaluate_version` branches to a document scorecard, saved as `evaluation.json` like today:
- labels: per label precision on emitted values, coverage, macro-F1, per-class support;
- spans: precision/recall/F1 per entity (exact offsets, and overlap);
- normalized fields: per entity and field, precision on emitted, coverage, against the gold
  object of the matching span;
- slots: per slot, list-level precision/recall of items.

Studio reads the same report endpoints; it must not break on the new shape (fields it does
not know are ignored or shown raw).

### Inference

`InferenceEngine` branches on `is_document`: lines → labels → spans → normalize → collect →
slots. Language detection, `reference_time`/timezone handling and response metadata are
unchanged. Date-like parsing uses the request's reference time and timezone.

## Delivery (each step ends in a version trained through the API)

1. **Labels**: document trainer for the 7 labels, intent rule, guard removed,
   `trainable_languages` lists `en`/`fr`, inference returns labels and label slots, label
   scorecard.
2. **Spans and list slots**: tagger on lines, `SlotDefinition.list`, entity values with
   verbatim text and `normalized: null`, span scorecard.
3. **Normalizers**: `normalize` in `def.yaml`, the five sources, lookups, field classifiers,
   collect, field scorecard; the full objects returned.

## Constraints

- Python 3.12, `uv`; existing stack (FastAPI, spaCy, scikit-learn, sentence-transformers).
- No new runtime network access. Encoders and tables ship with the image / artifacts.
- Public API changes are additive; message use cases' requests and responses are unchanged.
- No generated models or artifacts committed.

## Left to the builder

- Exact `def.yaml` key names and the metadata key for field confidences.
- Negative-line sampling rate, CV fold count, classifier head settings.
- Parser implementations (Duckling where it already covers the case, Python otherwise).
- How a classify field with very few examples per value behaves (merged into abstain is fine).

## Decisions recorded

- All labels, entities and slots, with the full normalized objects (owner, 2026-12-04).
- Approach A (owner, 2026-12-04).
- No fixed training-time budget (owner, 2026-12-04).
- Approved by the owner (2026-12-04): delivered in the three steps above; frozen embeddings,
  not SetFit; multilingual encoder for `fr`; intent fixed when one intent has data; segment
  classifier only when segments exist; precision target 0.90 by default; `decidedBy` /
  `confidence` emitted as constants.
- My call: lookups learned from training data, optional table files supported from the start;
  exporting the owner's full city / technology tables is separate data work.
