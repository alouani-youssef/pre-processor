# Roadmap

The build order for Pre-Processor. Phases follow the layer dependencies in [`ARCHITECTURE.md`](ARCHITECTURE.md): a layer is built only once the layer it consumes exists. Each phase gets its own design doc (`docs/superpowers/specs/`) and plan (`docs/superpowers/plans/`) before any code is written.

**Status:** ✅ done · 🔜 next · ⏳ planned

All the phases below are delivered. What remains is data work, the open decisions, and the known limitations listed under [Next](#next).

---

## ✅ Phase 1: Foundation

Delivered on `main`:
- Python 3.12 toolchain with the full dependency set
- pydantic-settings configuration
- typed contracts (`app.core.contracts`)
- use-case ontology schema and loader
- `uses_cases/reservation_management/def.yaml`
- Postgres with SQLAlchemy and an Alembic baseline
- `/health` and `/ready` (bounded by a deadline)
- tests, lint and type checks; the README

Design: `docs/superpowers/specs/2026-11-30-readme-and-foundation-design.md`

## ✅ Phase 1.5: Architecture v0.2 alignment

Delivered:
- **Ontology schema:**
  - per-type `constraints` on entities and slots (unknown keys are load errors; slot constraints may only tighten)
  - the `rating` type
  - a built-in `none` intent (never declared in a use case)
  - thresholds (language, intent, slot)
  - status `aliases` per language
  - slots that accept labels (`accepted_labels`)
- **Contracts:** `SlotValue` gains `confidence`, `reason` and `rejected`; `OpenBound` for open-ended counts (">6" → `{min: 7}`).
- **Ontology** rewritten to v3, EN/FR only. Feedback rating is a mix: an explicit `stated_rating` entity wins, and the `feedback_rating` label (1–5, from a classifier) fills in otherwise.

Design: `docs/superpowers/specs/2026-11-30-architecture-v02-alignment-design.md`

## ✅ Phase 2: Language identification & preprocessing (layer 0)

- the language policy: FastText `lid.176.ftz` with masking → reject if unsupported or uncertain. The engine detects the language itself; there is no caller override (owner).
- a capability registry: which language supports detection, normalization, tokenization
- normalization with an **offset map** back to the original text
- spaCy tokenization for EN and FR, with original offsets
- word features: shape, lowercase form, prefix/suffix, flags
- endpoints `/v1/detect`, `/v1/normalize`, `/v1/tokenize`, `/v1/process`, `/v1/languages`; model loading reported by `/ready`
- golden tests per language
- the FastText model and spaCy models downloaded into the Docker image at build time

Designs: `docs/superpowers/specs/2026-11-30-language-detection-design.md` (2a), `…-text-processing-design.md` (2b), `…-api-endpoints-design.md` (2c)

## ✅ Phase 3: Entity recognition & normalization (layers 1–2)

- the Duckling adapter (`app.extraction.duckling`): `number` and `time` dimensions, locale `en_US` / `fr_FR`, the request's reference time and timezone, timeouts, `ExternalServiceError` on failure; datetimes split into `date` and `time` parts, intervals as `{from, to}`
- pattern extractors: `reference`, `email`, `phone` (`phonenumbers`, default region `MA`, E.164), `rating` (`stated_rating`, `{value, scale}`)
- dictionary extractor: `status` (EN/FR aliases), exact, normalized and fuzzy (RapidFuzz ≥ 93) matching
- two-pass extraction: Duckling runs on the text with pattern spans blanked
- overlap resolution with configurable precedence; losing candidates kept in `rejected`
- entity-level constraint checks, recorded per entity as `fits`
- layer 1–2 scorecard: `python -m app.evaluation.entities`

Designs: `docs/superpowers/specs/2026-11-30-duckling-adapter-design.md`, `…-patterns-dictionary-design.md`, `…-aggregation-constraints-design.md`

## ✅ Phase 4: Dataset tooling

- loading and validating datasets against the ontology and [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md):
  - spans match the text, with no overlaps
  - `normalized` follows the formats
  - each type and slot is declared
  - `reference_time` is present
- quality reports: examples per intent and per slot, duplicates, train/eval overlap
- immutable dataset versions, recorded in Postgres

Delivered as `python -m app.datasets validate | report | register`. Design: `docs/superpowers/specs/2026-11-30-dataset-tooling-design.md`. The data was cleaned to v1.5 first (`docs/data/2026-11-30-annotation-fixes.md`).

## ✅ Phase 5: Intent classification (layer 3)

- TF-IDF (word and character n-grams) with Logistic Regression, one model per language
- a `none` intent and a threshold
- label classifiers for `policy_topic`, `modification_field` and `feedback_rating` (1–5)
- evaluation: macro F1 per language, plus per-intent precision and recall

Delivered as `python -m app.classification` (design: `docs/superpowers/specs/2026-11-30-intent-classification-design.md`). Intent accuracy is 91.9% (EN) / 92.3% (FR) overall, and **87.6% / 88.4% on base sentences**, the honest figure (45% of the eval messages are wrapped copies of others). The `none` threshold of 0.50 wrongly rejects 28% / 34% of in-scope messages: see the sweep, and calibrate in Phase 7. Feedback rating: 100% with the written rating winning (the classifier alone is a fallback). `policy_topic` (11 groups, scored per message): 52.5% / 35.0%; three groups have fewer than 10 examples. `modification_field` is derived from role slots in Phase 6 (decision #4).

## ✅ Phase 6: Slot tagging & resolution (layers 4–5)

- **spaCy `spancat_singlelabel`** per language instead of the planned CRF (decided with the owner): 1–16-token candidate spans, MultiHashEmbed over NORM/PREFIX/SUFFIX/SHAPE plus the static vectors of `en_core_web_md` / `fr_core_news_md`
- extractor clues as placeholder NORMs (`__time__`, `__reference__`, …)
- labels from span annotations, including role slots
- the intent is **not** a model input: predicted spans are filtered to the slots the intent defines
- slot confidence from the spancat score
- resolution: the overlapping typed entity supplies the value, `text` / `person` slots keep the exact span
- **selection rule:** the best candidate that passes the constraints and the threshold; otherwise `null`
- slot states: `filled`, `needs_confirmation`, `invalid`, `missing`, `empty`, `ambiguous` (rival within 0.10, value `null`); `reason` and `rejected` diagnostics
- evaluation: exact span and normalized-value match per slot

Delivered as `python -m app.slots`. Designs: `docs/superpowers/specs/2026-11-30-slot-tagger-design.md`, `…-slot-resolution-design.md`. No per-intent benchmark was run (owner: "go directly to the primary implementation").

## ✅ Phase 7: Evaluation, packaging & registry

- an end-to-end evaluation report per language, per intent, per slot (`python -m app.evaluation`)
- threshold calibration: intent (`none`) and slot confidence, swept 0.20–0.90 (`app.evaluation.calibration`); the language threshold stays configured
- immutable model packages (models, ontology snapshot, configuration, evaluation, checksums) (`python -m app.packaging`)
- a model registry with publish and rollback (`python -m app.registry`, Alembic migration `7a8b9c0d1e2f`)

## ✅ Phase 8: Inference API

- `/v1/parse?model=<use_case>[:<version>]`: all layers, for every registered use case at once (`app.inference`)
- the unified response (see TECHNICAL_SPECS §8) with diagnostics and timing
- choosing which model version to use per use case (Docker-style `model=<use_case>[:<version>|:latest]` reference, `MODEL_VERSIONS` pins and `/v1/models`); non-active versions load lazily with an LRU bound
- asynchronous training (`POST /v1/training` → `202` + model reference, `GET /v1/training/{model}` status) with input fingerprinting and reuse, and a use-case catalog (`GET /v1/use-cases`)
- asynchronous evaluation of every trained version on its own worker, re-queued after a restart; metrics at `GET /v1/metrics?model=`; on-demand `POST /v1/evaluate?model=`
- a second use case, `complaint_management` (EN)
- OpenAPI docs with tags, summaries and documented error responses

Designs: `docs/superpowers/specs/2026-12-02-multi-use-case-inference-design.md`, `…-versioned-use-case-artifacts-design.md`, `…-async-training-and-model-metrics-design.md`, `…-multi-use-case-evaluation-design.md`

## ✅ Phase 9: Studio read view

- a web UI at `/ui` (`ui/`, Vite + React) with Data (annotated utterances, intents, entities, slots, validation issues), Config (ontology) and Models (versions, training and evaluation reports) views
- read endpoints for it: `GET /v1/use-cases/{name}`, `…/datasets/{lang}/{split}`, `…/versions` and `GET /v1/models/{model}/training`; `/v1/metrics` falls back to disk for an explicit version
- bundled in the Docker image (Node build stage) and served by the API

## ✅ Phase 9b: Studio UX pass

- full-screen layout: top bar with a use-case switcher and the active model, resizable and collapsible panels in every view
- lazily loaded views (Recharts only with Models) behind an error boundary; a bundle check for the entry chunk
- the dataset endpoint pages, searches and filters on the server (`offset`, `limit`, `q`, `intent`, `entity`, `role`, `label`, `issues`) with facet counts, whole-file issue totals and file-level issues, from a cached parse
- Data view: search with highlights, filter dropdowns, pagination and page size, URL state and keyboard shortcuts; Config section index, Languages section and table filters; Models tile grid and metric-table filters

## ✅ Phase 10: Document use cases (foundation)

Long texts such as job postings, kept use-case agnostic: everything about jobs lives in `uses_cases/job_description/`.

- **Ontology:** `def.yaml` declares `input_fields`, `segments`, `dictionaries`, and per label `applies_to`, `input`, `rules`, `unstated`; the loader checks every referenced file (inside the folder, present, rule values allowed).
- **Building blocks:** `app.documents` (dataset contract, line segmenter, dictionary matcher, train-gated keyword rules), the sentence-encoder classifier (`app.classification.encoder`, `bge-small-en-v1.5` pinned) and precision-first thresholds (`app.evaluation.precision`).
- **`job_description` use case:** `def.yaml`, a `skills` dictionary and title rules.
- **Document trainer, step 1 (labels):** `POST /v1/training` trains the document labels of a document use case (pooled encoder embeddings, CV thresholds at `precision_target`), `/v1/parse` serves them with label slots, and the evaluation job writes a document scorecard. `job_description` v1.0.0-labels on the real data (eval 1,421 en / 76 fr): en `role_kind` precision 0.87 at 27% coverage, `seniority` 0.89 at 31%, `is_software_engineering_role` 0.97 at 100%, `arrangement` 0.85 at 8%; `sponsorship`, `contract_type`, `engagement` and most of fr abstain. Training: en 192 s, fr 16 s on a laptop CPU. Design: `docs/superpowers/specs/2026-12-04-document-trainer-design.md`.

Design: `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md` (see its status note)

---

## Data work (owner, in parallel)

Annotation follows [`docs/annotation-guidelines.md`](docs/annotation-guidelines.md). The 2026-11-30 clean-up (v1.5) is recorded in [`docs/data/2026-11-30-annotation-fixes.md`](docs/data/2026-11-30-annotation-fixes.md). Targets per language:

- **training:** 40–50 examples per intent, every slot of an intent at least 15–20 times, in at least 3 phrasings and positions
- **eval:** at least 20 examples per intent, never a rewrite of a training example
- **`none` intent:** 30–50 out-of-scope messages
- ✅ **`policy_topic`:** the 52 topics are mapped to 11 groups in the ontology (v4)
- ✅ **`none` in eval:** 20 out-of-scope messages per language (v1.7; review the drafts)
- **slot annotations on hard cases:** some RES600x messages carry values but no annotations
- ✅ **spans:** every span-type value has exact offsets (done in v1.5: 324 positions added or paraphrases replaced)
- ✅ **explicit ratings** renamed `stated_rating`, normalized `{value, scale}` (v1.5)
- ✅ **feedback rating label** (`1`–`5`) on every `feedback.submit` example (v1.7)
- ✅ **open-ended party sizes** normalized as `{min: N}` (v1.5)
- **phones:** give US numbers their `+1` (`555-9021`, `415.555.0182` will not parse under the `MA` default)
- **hard cases on purpose:** two numbers, from→to changes, names that are also ordinary words, French "une table", several values in one message
- **`job_description` dataset:** build `en/train.yaml` and `en/eval.yaml` in the standard dataset format (committed, like the other use cases) with the owner's export scripts, outside `src/app`; review a sample of the eval labels before trusting any score

## Open decisions

| # | Decision | Current position | Needed by |
|---|---|---|---|
| 1 | Success bar on the eval sets (e.g. slot F1 ≥ X, intent macro F1 ≥ Y) | not set | Phase 5 |
| 2 | Language and intent confidence thresholds | intent and slot calibrated on eval data (applied to packages); language configured | — |
| 3 | Slot tagger | **decided:** spaCy spancat, one per language | — |
| 4 | `modification_field`: classifier or derived from role slots | derived first, classifier if needed | Phase 6 |
| 5 | Phone `default_region` | **decided:** `MA`, used only for numbers without a country code; any country accepted, normalized to E.164 | — |

## Next

- **Document trainer, step 2 (spans and list slots):** span tagger on lines, `list: true` slots, entity values with their verbatim text.
- **Document trainer, step 3 (normalizers):** `normalize` in `def.yaml` (parse, lookup, classify, structure, collect) to return each entity's full normalized object.
- **Document label coverage:** most labels abstain below the 0.90 target (see Phase 10); candidates are richer label inputs, keyword rules, or a fine-tuned encoder.

- **Studio editor:** write the ontology and datasets from the UI via `PUT` with `If-Match: <revision>` (the read endpoints already return `revision`).
- **Studio emulator panel:** try `POST /v1/parse` against a chosen model version from the UI.
- **Ontology-driven labels:** the engine and the classification trainer hard-code `policy_topic` (for `policy.inquiry`) and `feedback_rating` (for `feedback.submit`); other use cases get no message labels.
- **Calibrated thresholds for artifact versions:** today only packages apply `recommended_thresholds`; versions trained over HTTP serve the `def.yaml` thresholds.
- **Remove `python-crfsuite`** from the dependencies (unused since the spancat decision).
- **`complaint_management` in French**, and Arabic language support (`ar` data exists; detection only).
- **Success bar** on the eval sets (decision #1).
