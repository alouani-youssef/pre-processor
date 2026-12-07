# Studio UI: read-only view of ontology, annotations, training and evaluation

**Status:** design · **Date:** 2026-12-02

## Intent

Today the only way to see a use case is to read its YAML (`uses_cases/<name>/def.yaml`, `<lang>/train.yaml`, `<lang>/eval.yaml`) and the JSON a model version leaves in `artifacts/<name>/<version>/`. Offsets in YAML are hard to check by eye, and evaluation reports are deep JSON trees.

We want a **web UI (the "Studio")** where, per use case, you can:

- see the **config**: intents, entities, slots per intent, labels, thresholds;
- see the **annotated utterances** per intent, with each annotated span highlighted in the sentence and named (the reference is the sketch below);
- see each **model version**: its training record and metrics, and its evaluation report.

The Studio **will become an annotation editor** (create slots, tag spans with the mouse or number keys, add utterances). **This first version only reads.** Everything in it is built so that editing can be added on the same screens, data model and API paths without rewriting them.

Reference sketch (from the request: an NLU annotation screen):

```
+--------------------+-----------------------------------------------------+-------------+
| INTENTS  ENTITIES  |  [en ▾] [train ▾]     11 utterances                 | SLOTS       |
| [Filter intents]   |  Tags: [0 party_size] [1 booking_date] ...          | party_size  |
| book-flight        |   1  do you guys fly to [Mumbai]                    | booking_date|
| cancel-flight      |   2  lets go to (paris)                             | ...         |
| get-prices         |   3  i want to travel to (Montreal) from (USA)      |             |
+--------------------+-----------------------------------------------------+-------------+
```

## Goals

1. One UI listing every registered use case (valid or not, as `GET /v1/use-cases` reports).
2. Per use case, three views: **Data** (annotations), **Config** (ontology), **Models** (training + evaluation).
3. Annotations shown inline: span text highlighted with a per-entity colour, entity name and role visible; message-level labels (`AnnotatedLabel`, e.g. `policy_topic`) shown as chips on the utterance.
4. The architecture (API paths, frontend data model, components) is ready for editing.

## Non-goals (this version)

- Any write: editing annotations or the ontology, adding utterances, **triggering training or evaluation** (`POST /v1/training`, `POST /v1/evaluate` are not called).
- Authentication / users. The UI is as open as the API is today.
- The "emulator" / try-a-sentence panel from the sketch (`POST /v1/parse`). Easy to add later; out of scope now.
- Comparing two model versions side by side.

## Anti-goals

- A UI that shows offsets or spans differently from what the trainer sees. The UI renders the offsets stored in the files, together with the issues found by the same validation training runs; it never re-derives spans.
- Read-only screens that must be thrown away to add editing (that is why we chose a React app; see Approaches).
- Copying another product's branding or look. The sketch gives the layout, not the visual identity.

## Approaches (decided)

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Separate React + TypeScript + Vite app in `ui/`, calling the API; built files served by FastAPI | Adds a Node toolchain and a Docker build stage; the only option where the read screens carry straight into the editor (text selection → offsets, key shortcuts, local state) |
| B | Jinja + HTMX pages rendered by FastAPI | No Node; fastest read-only screens; editor needs heavy client state, so the annotation view would be rewritten in JS later |
| C | One static HTML + plain JS page | No build; becomes unmaintainable once editing arrives |

The user picked **A**.

## Constraints

- Backend: FastAPI, Python 3.12, uv. Routers live in `src/app/api/`, response models in `src/app/api/schemas.py`, docs helper `error_responses` in `src/app/api/docs.py`. Routers are `/v1`-prefixed.
- Use cases are loaded with `load_registered_use_case(settings.use_cases_dir, name)` (`src/app/use_cases/catalog.py`), which raises `UseCaseNotFoundError`, `UseCaseValidationError`, `UseCaseNameMismatchError`. Existing endpoints map these to 404 / 422 (see `POST /v1/evaluate` in `src/app/api/v1.py`).
- Datasets are YAML with a `dataset:` header (`name`, `version`, `language`, `domain`, `entity_schema`, `reference_*`) and `examples:`; each example is a `DatasetExample` (`src/app/core/contracts/dataset.py`): `id`, `text`, `intent`, `entities: list[AnnotatedSpan | AnnotatedLabel]`. `AnnotatedSpan` has `type, value, start, end, normalized, role`; `AnnotatedLabel` has `type, value, normalized` (no offsets). Offsets are validated on load.
- Spans can **overlap** in the data (e.g. a date and a time annotated on the same words). The renderer must handle overlapping and nested spans.
- Model data already served: `GET /v1/models`, `GET /v1/metrics?model=` (evaluation report + per-language `classifiers`/`slots` training metrics, via `read_model_metrics`), `GET /v1/training/{model}` (job/evaluation status). `training.json` (fingerprint, checksums, `created_at`, ontology version) is **not** served yet.
- A dataset folder may exist for a language that the ontology does not declare (`reservation_management/ar/`). Such datasets are not trainable today.
- The server runs on port 3000 in Docker (`uvicorn app.server:app`). The Docker image currently has no Node.

## Design

### 1. Backend: new read endpoints

New router `src/app/api/studio.py` (tag `studio`), mounted with the others. The paths are resource-shaped so that `PUT`/`PATCH` can later sit on the same URLs.

| Method & path | Returns |
|---|---|
| `GET /v1/use-cases/{name}` | The validated ontology as JSON (the `UseCase` contract dumped with `mode="json"`), plus `revision` (SHA-256 of `def.yaml`, using `file_checksum` from `app.datasets.registry`) and `datasets` availability (`dataset_availability`). 404 unknown, 422 invalid. |
| `GET /v1/use-cases/{name}/datasets/{lang}/{split}` | `split ∈ {train, eval}`. The dataset header, every example (`id`, `text`, `intent`, `spans[]`, `labels[]`, split from `entities` by kind), `issues[]` and `revision` (SHA-256 of the file). 404 if the use case, language or file is missing; 422 only if the file is not parseable YAML or has no `dataset`/`examples` structure. |
| `GET /v1/use-cases/{name}/versions` | **Every version known on disk**, from the union of job records (`artifacts/.jobs/<use_case>/<version>.json`) and version folders (`artifacts/<use_case>/<version>/`), sorted newest first. Each item has `model`, `version`, the job record fields if one exists (`status`, `error`, `submitted_at`/`started_at`/`finished_at`, `evaluation{status,error,…}`), `has_training_record`, `has_evaluation`, and `active`/`loaded`. `active`/`loaded` come from the `ModelStore` when one exists; without a store they are `null`, and the endpoint never answers 503. *(User decision: list every version read from disk, not only servable ones.)* Folders without a job record get `status: null` (trained before job records existed, or by the CLI). |
| `GET /v1/models/{model}/training` | Content of `artifacts/<use_case>/<version>/training.json` (or 404). `{model}` follows `REFERENCE_PATTERN`. |

- `lang` is limited to the ontology's declared `languages`. Undeclared folders (like `ar`) return 404 and are not shown. *(Builder's call recorded: matches trainability; can be relaxed later.)*
- Datasets are a few hundred examples; endpoints return them whole, with **no pagination**. Filtering happens in the browser.
- `revision` is not used by the UI today. It exists so future writes can send `If-Match: <revision>` and get `409` on a concurrent change.
- **Validation issues are returned, not fatal.** *(Design call: the editor is where broken examples get fixed, so the read API must already serve them.)* The endpoint loads the raw YAML and runs the same checks training runs (`app.datasets.validation.validate()` against the ontology, as `src/app/training/service.py::_validate_datasets` does), and returns every `Issue` (`severity`, `code`, `example_id`, `message`) in `issues[]`. Every example is still served, as raw validated dicts mapped to `spans`/`labels`, so there is no second parser. A span whose offsets don't match its text is served with `invalid: true` and is not drawn in the text. The cross-split check (`validate_split`) is **not** run here, since it would need both files; it remains a training-time check.
- The UI shows issue counts in the header and a marker on each affected utterance. Errors and warnings are styled differently, and an "Only with issues" filter is available.
- Response schemas go in `schemas.py`. The ontology response may type the ontology as `dict[str, Any]` and wrap it, rather than duplicating the contract classes.

### 2. Serving the UI

- `ui/` at the repo root: Vite + React + TypeScript (strict), package manager **npm** (lockfile committed).
- **Dev:** `npm run dev` in `ui/`; Vite proxies `/v1`, `/health` and `/ready` to `http://localhost:3000`.
- **Prod:** `vite build` (`base: "/ui/"`) writes `ui/dist`. FastAPI mounts it at `/ui` with `StaticFiles(html=True)` **only if the directory exists**, plus an SPA fallback: unknown paths under `/ui/*` return `index.html`. The directory comes from a setting (`ui_dist_dir`, default `ui/dist`). `GET /` redirects to `/ui/` when the UI is mounted.
- **Docker:** a new `node:22-slim` stage runs `npm ci && npm run build`. The runtime stage copies `ui/dist` to `/app/ui/dist`.

### 3. Frontend structure

```
ui/src/
  api/          client.ts (fetch wrapper, typed errors), endpoints.ts, types.ts (mirror API schemas)
  model/        annotations.ts: Span, Label, Utterance, segment(text, spans) → render segments
  features/
    use-cases/  UseCaseList
    data/       DataView, IntentSidebar, EntitySidebar, UtteranceList, AnnotatedText, TagLegend, SlotPanel
    config/     ConfigView (Intents, Entities, Labels, Slots, Thresholds sections)
    models/     ModelsView, VersionDetail, EvaluationReport, MetricTable, ThresholdSweepChart
  components/   shared UI (Tabs, Table, Badge, Stat, Empty/Error states)
```

- Routing: React Router. URLs are shareable:
  `/ui/` (use cases) · `/ui/:useCase/data?lang=en&split=train&intent=…|entity=…` · `/ui/:useCase/config` · `/ui/:useCase/models/:version?`.
- Server state: TanStack Query (caching, loading/error states). No global client store now; the editor will add local draft state later.
- Styling: plain CSS with CSS variables (one stylesheet per feature, CSS modules). No component library. Light theme first.
- Charts: one dependency, **Recharts**, used only for the threshold-sweep chart.
- Each entity type gets a **stable colour** from a fixed palette, indexed by its position in the ontology's `entities` list. All views use the same colour, so the legend, the spans and the config table match.

### 4. Screens

**Use cases (`/ui/`).** A card per use case from `GET /v1/use-cases`: name, ontology version, languages, a train/eval availability grid per language, model versions with the active one marked (the card's `models` from `GET /v1/use-cases`; when no store is loaded, the card links to the Models tab, which reads from disk). Invalid use cases show their error and are not clickable. *(Design call:)* `discover_use_cases` keeps only the exception class name today. It will also keep the message, and `UseCaseInfo` gains an optional `error_message` field. This is an additive change to `GET /v1/use-cases`.

**Use case shell.** Header with the use-case name and tabs **Data · Config · Models**.

**Data (the sketch).** Three columns:

```
+---------------------+------------------------------------------------+-------------------+
| INTENTS | ENTITIES  | [en|fr]  [train|eval]   42 utterances           | Slots of intent   |
| [Filter…]           | Tags: [0 party_size][1 booking_date][2 …]      | party_size  req   |
| reservation.create 87|                                               |  ← party_size     |
| reservation.cancel 40|  1  Book a table for (3) people (tomorrow)…   | booking_date req  |
| …                   |  2  …  [policy_topic: deposit]                 | new_value (role:new)
| none            20  |                                                |  ← party_size,…   |
+---------------------+------------------------------------------------+-------------------+
```

- Left: tabs **Intents** / **Entities**, with a filter box. Intents list the ontology intents plus `none` when the data contains it, with the utterance count for the current language/split. Entities list ontology entities with their colour, type and occurrence count.
- Centre: language and split toggles; a count line; the **tag legend** (numbered entity chips for the entities this intent's slots accept, in the sketch's `0 | destination` style; display-only now, keyboard shortcuts later); then the numbered utterances. Each utterance shows its `id` faintly, the text with highlighted spans (hover shows entity, `value`, `normalized`, `role`), and label chips.
- Selecting an **entity** instead of an intent lists every utterance (any intent) that contains it, grouped by intent.
- Right: for the selected intent, its **slots** from `def.yaml`: name, `required`, accepted entities/labels with colour dots, accepted roles, slot constraints. With an entity selected: its definition (type, extractor hint, constraints, allowed values).
- A soft hint when an intent has fewer utterances than the per-language target in `ROADMAP.md`. *(Builder's call: hard-code the target in one constant for now.)*

**Annotated text rendering.** `segment(text, spans)` cuts the text at every span boundary into segments, each carrying the list of spans covering it. A span that overlaps no other span renders as a coloured highlight with the entity name as a small tag at its end. *(Design call:)* when spans overlap or nest, **every span in that overlap group** renders as a stacked underline, one per span in its own colour, with name tags. This way a span never looks two different ways. This is a pure function with unit tests. Later, the editor will use the same function and map browser selections back to `[start, end)`.

**Config.** Sections:
- **Thresholds**: configured language/intent/slot thresholds next to the active model's `recommended_thresholds`.
- **Languages.**
- **Intents** (name, description).
- **Entities** table: colour, name, type, extractor hint, constraints, allowed values, aliases per language, collapsed.
- **Labels**: allowed values, groups.
- **Slots per intent.**
- A footer with ontology version and `revision`.

**Models.** A version list on the left, from `GET /v1/use-cases/{name}/versions`. It shows status badges (succeeded, failed, running, queued), active/loaded badges and an evaluation badge, newest first. Failed versions show their error, and running versions refresh every few seconds. Metrics panels appear only when the files exist. `/v1/metrics` is called only for versions with a version folder. It reads from disk too, so it works without a loaded store. *(Builder: check that `/v1/metrics` resolves an explicit version without the store; if not, make it fall back to disk the same way.)* Selecting a version shows:

- **Training**: `training.json` (created at, ontology version, languages, fingerprint, input checksums) and the per-language training metrics from `/v1/metrics` (train/dev/eval example counts, epochs; intent classifier and slot tagger scores).
- **Status**: from `GET /v1/training/{model}`, including the evaluation status. This is read only, with no retry or evaluate buttons.
- **Evaluation**: shown per language, with a language switch.
  - Headline tiles: intent argmax/thresholded accuracy and macro-F1, none rejection, false rejection, slot span micro P/R/F1, slot value accuracy.
  - The **threshold-sweep chart** (macro-F1, accuracy, false rejection by threshold), marking the configured threshold and the calibrated best threshold.
  - A **per-intent table** (P/R/F1/support, sortable, low F1 highlighted).
  - **Per-slot** span and value tables, slot state counts and label metrics.
  - `intent_base` is shown as "base classifier" next to the main one.
- An "Not evaluated yet" empty state when `evaluation` is null.

Unknown keys in the reports are ignored without errors, so new metrics don't break the UI.

### 5. Editor-readiness (what this version must already do)

- The API paths above are the paths future writes use (`PUT …/datasets/{lang}/{split}` with `If-Match: revision`).
- `model/annotations.ts` types mirror `AnnotatedSpan` / `AnnotatedLabel`, including `role` and `normalized`, so drafts can be edited without changing types.
- `AnnotatedText` takes spans as props and has an unused optional `onSelectRange` prop slot. It must not depend on query hooks, so the editor can feed it draft state.
- Tag legend numbering is computed from the same ordered list the future shortcuts will use.

### 6. Testing

- Backend: unit tests in `tests/unit/api/test_studio.py` using the real `uses_cases/` files and `artifacts/` (as the existing API tests do). They cover:
  - the ontology endpoint: 200, unknown 404, `revision` present;
  - the dataset endpoint: train/eval 200, spans and labels split, undeclared language 404, missing file 404;
  - the training-record endpoint: 200 and 404;
  - the versions endpoint: lists versions from job records and from folders, includes failed jobs with their error, works with no model store;
  - UI mount on and off, and SPA fallback.
- Frontend: Vitest + Testing Library.
  - `segment()` cases: no spans, adjacent, overlapping, nested, span at text end, non-ASCII (`é`, emoji: offsets are Python code points, JS strings are UTF-16, see below).
  - Rendering of `AnnotatedText`, and one smoke test per view with mocked API.
- Offsets are **Python code-point indices**, while JS slices by UTF-16 units. `segment()` must convert (e.g. with `Array.from(text)`) so emoji and other astral characters don't shift spans. This needs a dedicated test.

### 7. Docs

- `README.md`: a "Studio UI" section with dev and prod run instructions.
- `TECHNICAL_SPECS.md`: the three new endpoints.
- `ARCHITECTURE.md`: a short paragraph on `ui/` and how it is served.
- `ROADMAP.md`: Studio editor as open work.

## Left to the builder

- Exact visual styling, palette values, spacing and typography, within "clean, light, dense enough for 100+ utterances".
- Whether the tag legend wraps or scrolls when an intent accepts many entities.
- Component breakdown below the feature level.
- Pinning exact Node / package versions (latest stable at build time).
