# Studio UX pass: full-screen studio, lazy loading, server-side pagination and filtering

**Status:** design · **Date:** 2026-12-02 · **Builds on:** `2026-12-02-studio-ui-design.md` (read-only Studio, branch `feature/studio-ui`)

## Intent

The first Studio works, but it is impractical to use. It sits in a 1100px centred column on wide screens. It ships as one 740 KB bundle. The Data view renders every utterance at once (664 for `reservation_management` en/train) and offers only a name filter. A studio is a workspace: it should fill the screen, load what you look at, and let you narrow the data quickly.

The user asked for:
- a practical UI that uses all the available space,
- lazy loading,
- pagination and filtering, **done on the server**.

## Goals

1. **Full-screen layout.** A fixed top bar, then panels that fill the viewport height. Each panel scrolls on its own; nothing scrolls the whole page. The side panels can be resized and collapsed, and their sizes are remembered.
2. **Lazy loading.**
   - Each view (Data, Config, Models) is a separate chunk, loaded when you first open it. Recharts loads only with Models.
   - The Data view fetches one page of utterances at a time and prefetches the next page.
3. **Server-side pagination and filtering of utterances.** The available filters are:
   - search text,
   - intent,
   - entity type,
   - role,
   - label type,
   - "has issues" (any, error or warning only).

   Sidebar counts come from the server, and all filter, page and page-size state lives in the URL, so it can be shared and survives a reload.
4. **Practical, dense presentation.**
   - Compact utterance rows: number, id, intent chip when not filtering by intent, annotated text, label chips, issue marker.
   - Keyboard: `/` focuses search; `[` and `]` go to the previous and next page.
   - Clear empty and loading states.
5. **The other views use the space too.**
   - Use-case list: a full-width grid.
   - Config: a section index on the left with anchors and a full-width content area; the entities table gets a filter box.
   - Models: the version list on the left; on the right, tiles in a responsive grid, a wide chart, and metric tables with a filter box and sorting.

## Non-goals

- Editing (still read-only). The layout leaves room for an editor toolbar later.
- Server-side pagination of versions, metric tables or ontology sections. They are small (tens of rows), so filtering and sorting stay in the browser. *(Design call: only the utterance lists can grow large.)*
- Virtualized lists. Pages are capped at 200 rows, which render fine.
- A theme or dark mode.

## Anti-goals

- Paging that hides problems. File-level issues and issue totals are always reported for the whole file, not just the current page.
- Filters that disagree with the sidebar counts.
- A page that jumps or blanks while the next page loads. The previous page stays visible until the new one arrives.

## Approaches (decided)

| | Approach | Trade-off |
|---|---|---|
| **A (chosen by the user)** | Server-side pagination and filtering on the existing dataset endpoint, with query params plus facet counts | Backend work and tests; scales as datasets grow; matches the future editor (one utterance at a time) |
| B | Load everything once; page and filter in memory with a virtualized list | No backend change, but downloads the whole file up front; rejected by the user |

## Design

### 1. Backend: paged, filtered dataset endpoint

`GET /v1/use-cases/{name}/datasets/{lang}/{split}`: same path, new query params. All params are optional.

| Param | Meaning |
|---|---|
| `offset` | int ≥ 0, default 0 |
| `limit` | 1–200, default 50 |
| `q` | case-insensitive substring match on the example `text` or `id` |
| `intent` | exact intent name |
| `entity` | the example has at least one valid span of this type |
| `role` | the example has a span with this role |
| `label` | the example has a label of this type |
| `issues` | `any` \| `error` \| `warning`: the example has an issue of that severity (`any` means either) |

The filters combine with AND.

**Counting and attribution rules** *(design calls, from the builder check)*:
- **Invalid spans are ignored.** Spans flagged `invalid` never count for the `entity` or `role` filters or facets, the same rule the sidebar already uses.
- **Facets count examples, not occurrences.** An example with two `booking_date` spans adds 1 to `booking_date`.
- **Issue attribution.** An issue is attached to **every** served example whose `id` equals its `example_id`, so a duplicate id flags each copy. An issue goes to `file_issues` if its `example_id` is null or empty, or matches no example **in the whole file** (never "not on this page"). `issue_totals` counts issues, not examples.
- **Issues facet.** `facets.issues` = `{any, error, warning}`, counting examples, so the issues dropdown shows counts like the others.
- **`q`** matches `text` and `id` only, not entity values.

The response keeps `use_case, language, split, header, revision` and changes or adds:

- `examples`: only the requested page, in file order. Each example gains its own `issues: StudioIssue[]`.
- `total`: the number of examples matching the filters. `total_all`: the number of examples in the file.
- `offset` and `limit`, echoed back.
- `facets`: `{ intents: {name: count}, entities: {type: count}, roles: {...}, labels: {...} }`. These are computed over the examples matching **all filters except the facet's own dimension**. *(Design call: this is the usual faceted search, so a count tells you what you would get by clicking it.)*
- `issue_totals`: `{error, warning}` for the whole file.
- `file_issues`: the issues whose `example_id` is null or matches no served example. These are always returned in full.
- The top-level `issues` list is removed, since it is replaced by the per-example issues, `issue_totals` and `file_issues`. The only consumer is the Studio UI. The builder updates every other place that mentions it: tests, README and TECHNICAL_SPECS. *(Design call.)*

**Parse once, page many.** The parsed examples, the validation issues and the file's `revision` (its SHA-256, computed once at parse time) are cached in process. The cache key is the dataset path with its `mtime_ns` and size, plus `def.yaml`'s `mtime_ns` and size. The loaded ontology is cached under the same `def.yaml` key. The cache is a small LRU of 16 entries. This way, paging and filtering don't re-read and re-validate the YAML on every request, and editing a file invalidates its entry.

Errors are unchanged: 404 for an unknown or undeclared language or a missing file; 422 for unparseable YAML, non-UTF-8 content, or no `dataset` mapping. Invalid query params get FastAPI's 422.

### 2. Frontend: layout shell

- `UseCaseShell` becomes the full-viewport frame: `height: 100vh`, a CSS grid with rows `auto 1fr`. The top bar holds:
  - the use-case name and a switcher listing the other use cases,
  - the Data · Config · Models tabs,
  - on the Data view, the language and split toggles,
  - on the right, the active model and its status badge.
- Views fill the remaining height. Each view uses a `SplitPane` component (new, no library): left, centre and right panels, with drag handles to resize them and a collapse toggle on each side panel. Widths are stored in `localStorage` per view. Only the panels scroll.
- The `.page` max-width is removed everywhere. The use-case list uses the full width.

### 3. Frontend: lazy loading

- `App.tsx` loads `DataView`, `ConfigView` and `ModelsView` through `React.lazy`, each inside a `Suspense` fallback that matches the panel skeleton. An error boundary wraps the outlet, so a crash in one view shows an error panel instead of a blank app.
- The production bundle is split into chunks, so the initial JavaScript no longer contains Recharts or the views.
- `useDatasetPage(name, lang, split, params)` uses TanStack Query with `placeholderData: keepPreviousData`, and prefetches `offset + limit`.

### 4. Frontend: Data view

```
+--------------------------------------------------------------------------------------------------+
| reservation_management ▾ │ Data  Config  Models │        [en|fr] [train|eval] │  v1.0.0 ● active  |
+-----------------+--------------------------------------------------------------+-----------------+
| INTENTS|ENTITIES| 🔍 search… (/)  [entity ▾][role ▾][label ▾][issues ▾]  ✕ clear | SLOTS / ENTITY  |
| [filter…]       | 87 of 664 · intent: reservation.create      [50 ▾]  ‹ 1 2 … 2 ›|                 |
| ▸ res.create 87 | ⚠ File issues (1) ▸                                          | party_size  req |
|   res.cancel 40 | Tags: [0 party_size] [1 booking_date] …                      |  ← party_size   |
|   …             |  51 RES051  Book a table for (3) people (tomorrow) …  ⚠      | …               |
|  (scrolls)      |  (scrolls)                                                   |  (scrolls)      |
+-----------------+--------------------------------------------------------------+-----------------+
```

- **Left sidebar:** the Intents and Entities tabs. Counts come from `facets`. Clicking an item sets that filter; clicking it again clears it. The sidebar's own filter box narrows the list locally.
- **Toolbar:**
  - Search is debounced by 300 ms and focused with `/`.
  - The entity, role, label and issues dropdowns are filled from `facets`.
  - A "clear all" control resets the filters.
  - It shows the result count (`total` of `total_all`), a page-size select (25, 50, 100, 200), and pagination (first, previous, numbered pages with ellipsis, next, last; `[` and `]` keys).
  - Changing a filter resets to page 1.
- **Utterance rows:** dense. The global number is `offset + i + 1`. The intent chip appears only when no intent filter is set. Search matches are highlighted in the text without breaking the span highlighting.
- **File issues:** a collapsible bar listing `file_issues`, always visible when there are any. The header shows `issue_totals`.
- **Right panel:** unchanged content (`SlotPanel` / `EntityPanel`), now in its own scrolling panel.
- **URL:** `?lang&split&intent&entity&role&label&issues&q&page&size`. Unknown values fall back to their defaults, and the URL is rewritten with `replace`. A selected intent, entity or other filter value that is missing from the facets (a stale link) still shows in the sidebar or dropdown, with count 0, so it can be cleared. A `page` beyond the last page is clamped to the last page. *(Design calls.)*
- **Shortcuts** (`/`, `[`, `]`) are ignored while focus is in a text input or select.

### 5. Frontend: Config and Models

- **Config:** a left index of section anchors (Thresholds, Languages, Intents, Entities, Labels, Slots) and a scrolling content area that fills the width.
  - Adds the missing **Languages** section.
  - The Entities table gets a filter box (by name or type), and the Slots section a filter by intent.
- **Models:** a resizable left version list, with the detail filling the rest.
  - Tiles go in an auto-fill grid; the chart takes the full width.
  - Every `MetricTable` gets a filter box and keeps sorting.
  - The language switch moves into the detail header.

## Testing

- **Backend** (`tests/unit/api/test_studio.py`):
  - paging bounds (offset past the end gives an empty page with the right `total`; `limit` above 200 gives 422);
  - each filter alone and combined;
  - `q` matching the id and the text, case-insensitively;
  - facet counts excluding their own dimension;
  - `issue_totals` and `file_issues` independent of the page;
  - cache invalidation when the file changes (rewrite the file, then expect new content);
  - a non-UTF-8 file still returns 422.
- **Frontend** (Vitest):
  - `SplitPane` resizes and collapses, and the size persists;
  - the Data view puts filters into the URL and the query params, resets the page on a filter change, and moves pages with `[`/`]`, keeps the previous page visible while loading, and shows `total`;
  - file issues render;
  - the lazy routes render their fallback, then the view;
  - the error boundary catches a throwing view;
  - the Config entities filter and the `MetricTable` filter work.
- **Build:** after `npm run build`, the initial JS chunk does not contain the Recharts code. Check by grepping the built entry chunk for a Recharts marker, or with a size check.

## Package manager

npm stays the package manager: `ui/package-lock.json` and the Dockerfile's `npm ci` are kept. The user's untracked pnpm files and uncommitted `package.json` edits are left alone and never committed. *(Default taken when the user approved the doc without choosing.)* If a dependency is needed, add it with npm. None is planned.

## Left to the builder

- Exact styling, spacing and the drag-handle look, within "dense, calm, full-height".
- The pagination component's exact shape.
- How search highlights combine with span highlights, as long as span offsets stay exact.
- LRU implementation details (`functools.lru_cache` on a key tuple is fine).
