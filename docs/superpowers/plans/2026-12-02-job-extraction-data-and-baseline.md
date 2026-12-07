# Job Extraction: Data Preparation and Baseline (J0–J1) Implementation Plan

> **Status (2026-12-03): superseded.** Executed, then the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the 94 job cases into a reviewed-ready document dataset (70 train / 24 eval) with a seeded skills dictionary, and measure a precision-first TF-IDF baseline for every field of the expected job schema.

**Architecture:** A generic `app.documents` package holds the document dataset contract, the line segmenter and the dictionary matcher. Later phases reuse all three for every document use case. Job-specific tooling is data tooling, not engine code: `app.datasets.jobs` (load, split, prepare) and `app.evaluation.jobs` (scorecard, baseline). Nothing is registered as a use case yet. `uses_cases/job_description/` gets no `def.yaml` until J2, so the catalog, Studio and training ignore it.

**Tech Stack:** Python 3.12, Pydantic v2, PyYAML, rapidfuzz, scikit-learn (the existing `TextClassifier`), pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md`

## Global Constraints

- English only; `language: en`.
- Work on a new branch `feature/job-extraction` from `main`. Do not touch `ui/`.
- Commit messages carry no co-author trailers and no mention of Claude.
- `jobs/` is gitignored, so unit tests never read `jobs/`. They build cases in `tmp_path` with the helper from Task 3. Real-data steps are manual verification steps.
- The generated datasets hold the posting texts, so `uses_cases/job_description/en/` is gitignored. `uses_cases/job_description/dictionaries/` is committed.
- No `uses_cases/job_description/def.yaml` in this plan.
- Precision first: a component abstains (`None`, `unknown`, or no item) rather than guessing. Scorecards report precision first, then recall or coverage, then F1.
- Target precision for baseline thresholds: `0.90` (spec targets table).
- Eval size: 24 postings. Near-duplicate threshold: rapidfuzz `token_set_ratio ≥ 90` on `title + "\n" + description[:300]`, lowercased.
- Offsets are Python code-point indices. For every span, `field_text[start:end] == value`.
- Skill dictionary seeded from the **train split only**, so eval recall is honest.
- Uncoded requirements (`code: null`) are kept in the gold data, excluded from the requirement targets, and reported as `uncoded_recall`.

## Review Focus

1. **A requirement text that occurs several times, once inside a heading** ("Python" in "Python Developer" and in a bullet). Alignment must pick the bullet, not the heading. Pinned in Task 4.
2. **Postings with Windows line endings, tabs, and the `   \n   \n` whitespace-only lines found in the cases.** Segments must stay exact slices with no empty segments. Pinned in Task 2.
3. **Skills whose names contain regex or boundary characters** (`C++`, `C#`, `.NET`, `Node.js` at the end of a sentence, `CI/CD`). They must match, and `C` must not match inside `C++`. Pinned in Task 5.
4. **A label class seen in eval but not in train** (11 single-example role kinds). The baseline must abstain or be wrong, never crash, and the scorecard must count it in support. Pinned in Task 7.
5. **A posting whose `expected.requirements` is empty or whose `yearsRequired` is `null`.** It contributes no false negatives, and every predicted value counts as a false positive. Pinned in Task 6.

---

### Task 1: Document dataset contract

**Files:**
- Create: `src/app/documents/__init__.py`, `src/app/documents/dataset.py`
- Test: `tests/unit/documents/__init__.py`, `tests/unit/documents/test_dataset.py`

**Interfaces:**
- Produces (in `app.documents.dataset`, re-exported from `app.documents`):
  - `DocSegment(FrozenModel)`: `start: int`, `end: int`, `label: str`, `source: Literal["auto", "reviewed"] = "auto"`
  - `DocEntity(FrozenModel)`: `type: str`, `field: Literal["title", "text"] = "text"`, `start: int`, `end: int`, `value: str`, `normalized: str | None = None`, `attributes: dict[str, Any] = {}`
  - `DocExample(FrozenModel)`: `id: str`, `title: str`, `text: str`, `intent: str`, `labels: dict[str, str]`, `segments: list[DocSegment]`, `entities: list[DocEntity]`, `expected: dict[str, Any]`
  - `DocDataset(FrozenModel)`: `name: str`, `version: str`, `language: LanguageCode`, `kind: Literal["document"]`, `domain: str`, `examples: list[DocExample]`
  - `load_document_dataset(path: Path) -> DocDataset`: the file is `{"dataset": {...header, "examples": [...]}}`, the same top level as existing datasets.
  - `dump_document_dataset(ds: DocDataset, path: Path) -> None`: `yaml.safe_dump(..., sort_keys=False, allow_unicode=True, width=100)`. Creates parent directories.
  - `split_issues(train: DocDataset, eval_: DocDataset) -> list[str]`: one message per id present in both.

- [ ] **Step 1: Write the failing tests** in `tests/unit/documents/test_dataset.py`:
  - `test_round_trip(tmp_path)`: dump a one-example dataset, load it back, `== original`.
  - `test_entity_value_must_match_its_field`: `DocEntity(field="text", start=0, end=4, value="Java")` inside an example whose text is `"Rust and Go"` raises `ValidationError` whose message contains `"does not match"`.
  - `test_title_entity_checks_title`: `field="title"` with offsets into the title validates.
  - `test_segments_must_be_sorted_and_disjoint`: segments `(0,10)` and `(5,12)` raise `ValidationError` containing `"overlap"`.
  - `test_segment_out_of_bounds`: `end > len(text)` raises.
  - `test_duplicate_example_ids`: two examples with id `"1"` raise, message contains `"duplicate"`.
  - `test_split_issues_reports_shared_ids`: train ids `{"1","2"}`, eval ids `{"2","3"}` → `["example 2 is in both train and eval"]`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/documents/test_dataset.py -v`. Expected: FAIL (module not found).
- [ ] **Step 3: Implement** the models and functions above. Put the offset and value checks in a `DocExample` `model_validator(mode="after")` and the duplicate-id check in `DocDataset`.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then `uv run ruff check src tests && uv run mypy src`. Expected: clean.
- [ ] **Step 5: Commit**
```bash
git add src/app/documents tests/unit/documents docs/superpowers/specs/2026-12-02-job-description-extraction-design.md docs/superpowers/plans/2026-12-02-job-extraction-data-and-baseline.md
git commit -m "feat(documents): document dataset contract with offset checks"
```

### Task 2: Line segmenter

**Files:**
- Create: `src/app/documents/segmentation.py`
- Test: `tests/unit/documents/test_segmentation.py`

**Interfaces:**
- Produces: `Segment(FrozenModel)`: `start: int`, `end: int`, `text: str`, `kind: Literal["heading", "bullet", "paragraph"]`, `heading: str | None`; and `segment(text: str, max_chars: int = 400) -> list[Segment]`.

Rules (the spec leaves these to the builder; they are fixed here):
- Lines split on `\n`. `\r` and surrounding whitespace are trimmed from the segment span. Whitespace-only lines are skipped.
- **Bullet:** the line starts with the marker `^\s*(?:[*\-•·▪–]|\d{1,2}[.)])\s+`. The segment starts after the marker.
- **Heading:** not a bullet, at most 8 words, and does not end in `.`, `;` or `,`.
- **Paragraph:** everything else. A paragraph longer than `max_chars` is split at `(?<=[.!?])\s+(?=[A-Z])` into several paragraph segments.
- `heading` holds the text of the most recent heading segment, with its trailing `:` stripped, or `None` before the first one. A heading segment carries its own text.
- Invariant: `text[s.start:s.end] == s.text`, and `s.text` is non-empty with no leading or trailing whitespace.

- [ ] **Step 1: Write the failing tests:**
  - `test_headings_bullets_paragraphs`: on `"Who We Are\n\nFlosum builds software for enterprises.\n\nRequirements:\n\n * 5+ years of Node.js\n * TypeScript"`, the kinds are `["heading","paragraph","heading","bullet","bullet"]`, the bullet texts are `"5+ years of Node.js"` and `"TypeScript"`, and both bullets have `heading == "Requirements"`.
  - `test_offsets_are_exact_slices`: for the input above plus `"A\r\n\t * B\n   \n   \nC."`, every segment satisfies the invariant, and no segment's text is empty.
  - `test_long_paragraph_is_split`: a 3-sentence paragraph of 450 characters with `max_chars=400` gives 3 paragraph segments.
  - `test_numbered_bullets`: `"1. Python\n2) SQL"` gives 2 bullets.
  - `test_empty_text`: `segment("") == []`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/documents/test_segmentation.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `segment` in `src/app/documents/segmentation.py` and re-export `Segment` and `segment` from `app.documents`.
- [ ] **Step 4: Run** the test file. Expected: PASS. Then ruff and mypy.
- [ ] **Step 5: Commit** `feat(documents): line segmenter with headings and bullets`.

### Task 3: Job cases loading and leak-free split

**Files:**
- Create: `src/app/datasets/jobs.py`
- Test: `tests/unit/datasets/job_cases.py` (helper), `tests/unit/datasets/test_job_split.py`

**Interfaces:**
- Produces (in `app.datasets.jobs`):
  - `JobCase` (frozen dataclass): `id: str`, `title: str`, `description: str`, `expected: dict[str, Any]`
  - `load_cases(cases_dir: Path) -> list[JobCase]`: every `*.json` file, sorted by id.
  - `near_duplicate_groups(cases: Sequence[JobCase]) -> list[int]`: a group id per case, using union-find over pairs at or above the near-duplicate threshold (Global Constraints).
  - `split_cases(cases: Sequence[JobCase], eval_size: int = 24) -> tuple[list[str], list[str]]`: `(train_ids, eval_ids)`.
- Test helper `make_case(id: str, title: str = "Engineer", description: str = "We build things.", **expected: Any) -> JobCase` fills the missing `expected` keys with neutral defaults: `openings=[]`, `roleKind="other"`, `seniority="unstated"`, `yearsRequired=None`, `contractMonths=None`, `requirements=[]`, `groups=[]`, `requiredLanguages=[]`, `sponsorship="unstated"`, `salary=None`, `junkFlags=[]`. A second helper, `write_cases(dir: Path, cases) -> None`, writes the case JSON format (`{"id", "input": {"title","description"}, "expected"}`).

Split algorithm (decided here):
1. Stratum of a case = `(seniority, roleKind)` when that `roleKind` has at least 5 cases overall, else `(seniority, "rare")`.
2. A group takes the stratum of its member with the smallest id.
3. Order groups by `sha1(min id)`.
4. Eval quota per stratum = `eval_size × stratum_size / total`, using largest remainders so the quotas sum to `eval_size`.
5. Walk the groups in order and put a whole group into eval while its stratum's quota (counted in cases) is unmet and adding it does not exceed the quota by more than 1. Everything else goes to train.

- [ ] **Step 1: Write the failing tests:**
  - `test_load_cases_reads_json(tmp_path)`: two cases written with `write_cases` and read back by `load_cases`, sorted by id.
  - `test_near_duplicates_grouped`: two cases with the same title and descriptions differing by one word share a group. A third, different case has its own group.
  - `test_split_sizes_and_determinism`: 94 singleton cases with varied strata give `len(eval)==24` and `len(train)==70`, identical on a second call, with no id in both.
  - `test_groups_never_cross`: a near-duplicate pair is entirely in train or entirely in eval.
  - `test_large_strata_represented`: every stratum with at least 4 cases has at least one eval case.
- [ ] **Step 2: Run** `uv run pytest tests/unit/datasets/test_job_split.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** in `src/app/datasets/jobs.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS. Then ruff and mypy.
- [ ] **Step 5: Commit** `feat(datasets): job cases loader and leak-free stratified split`.

### Task 4: Prepare the job dataset (alignment, pre-labels, skills dictionary, CLI)

**Files:**
- Modify: `src/app/datasets/jobs.py` (append)
- Modify: `src/app/datasets/__main__.py`: add `prepare-jobs` to the `command` choices, plus `--cases`, `--out` and `--eval-size`. Dispatch it before `load_use_case`, and update the module docstring.
- Modify: `.gitignore`: add `uses_cases/job_description/en/`
- Test: `tests/unit/datasets/test_job_prep.py`

**Interfaces:**
- Consumes: Task 1 models, `segment` (Task 2), `JobCase` / `load_cases` / `split_cases` (Task 3).
- Produces (in `app.datasets.jobs`):
  - `SEGMENT_LABELS = ("about", "responsibilities", "req_main", "req_must", "req_nice", "benefits", "location", "compensation", "apply", "noise")`
  - `AMBIGUOUS_ALIASES = frozenset({"go", "rust", "swift", "react", "dart", "r", "c", "spring", "express", "rails"})`
  - `align_requirements(case: JobCase, segments: list[Segment]) -> tuple[list[DocEntity], list[str]]`: `(entities, unaligned requirement texts)`
  - `prelabel_segments(segments: list[Segment], entities: list[DocEntity]) -> list[DocSegment]`
  - `seed_skills(cases: Sequence[JobCase]) -> dict[str, dict[str, list[str]]]`: `code → {"aliases": [...], "ambiguous_aliases": [...]}`
  - `to_example(case: JobCase) -> DocExample`
  - `PrepReport` (dataclass): `train: int`, `eval: int`, `unaligned: list[tuple[str, str]]`, `train_codes: int`, `eval_only_codes: list[str]`
  - `prepare_jobs(cases_dir: Path, out_dir: Path, eval_size: int = 24) -> PrepReport`

Decisions:
- **Alignment.** Each requirement `text` is searched case-insensitively with `(?<![\w])` + `re.escape(text)` + `(?![\w])`. Matches are tried in this order:
  1. the first match inside a non-heading segment of the description;
  2. the first match anywhere in the description;
  3. the first match in the title (`field="title"`).
  
  Otherwise the requirement is unaligned. The entity gets `type="skills"`, `value` = the exact slice, `normalized` = `code`, and `attributes` = `{"kind", "group", "years"}` from the requirement.
- **Pre-labels.**
  - A non-heading segment that contains requirement entities is labeled `req_<kind>` of those entities. On a tie between kinds, the order is main > must > nice.
  - Any other segment (including headings) takes the first keyword match on its `heading` (casefolded substring), in this order:
    - `nice to have`, `bonus`, `preferred`, `plus` → `req_nice`
    - `requirement`, `qualification`, `must have`, `you have`, `looking for`, `skills` → `req_must`
    - `responsibilit`, `what you'll do`, `what you will do`, `day to day`, `the role` → `responsibilities`
    - `benefit`, `perks`, `we offer`, `what you get`, `why join` → `benefits`
    - `salary`, `compensation`, `pay` → `compensation`
    - `location` → `location`
    - `apply`, `how to` → `apply`
  - Anything left over is `about`. Every pre-label has `source="auto"`.
- **Example.** `intent="job.posting"`, `text=description`, `labels={"role_kind": roleKind, "seniority": seniority, "sponsorship": sponsorship}`, and `expected` copied verbatim.
- **Skills dictionary.** Coded requirements from the train cases only. Aliases are the distinct requirement texts, sorted case-insensitively, with the first spelling seen kept for each casefolded form. An alias whose casefold is in `AMBIGUOUS_ALIASES` is also listed under `ambiguous_aliases`.
- **Outputs.** Under `out_dir`:
  - `en/train.yaml` and `en/eval.yaml` (`DocDataset` with `name=job_description_<split>`, `version="1.0"`, `domain="job_description"`, `kind="document"`)
  - `dictionaries/skills.yaml` (`{"skills": {code: {...}}}`)
  - `en/prep_report.json`
- **CLI.** `uv run python -m app.datasets prepare-jobs --cases jobs/en/cases --out uses_cases/job_description` prints the train/eval counts, the number of unaligned requirements (each listed as `id: text`) and the eval-only codes. It returns 0.

- [ ] **Step 1: Write the failing tests** (cases built with `make_case`):
  - `test_alignment_prefers_bullet_over_heading`: title `"Python Developer"` and description `"Python Developer\n\nRequirements\n * Python and SQL"` with requirement `{"text":"Python","code":"python","kind":"must",...}` → the entity's `field=="text"`, it lies inside the bullet, and `value=="Python"`.
  - `test_alignment_falls_back_to_title`: a requirement only in the title gets `field=="title"`.
  - `test_unaligned_is_reported`: a requirement text absent from the posting is returned in the unaligned list.
  - `test_word_boundaries`: `"Go"` is not found inside `"Google"`.
  - `test_prelabel_kinds_and_headings`: a bullet with a must skill → `req_must`; a bullet under `"Nice to have:"` with no skill → `req_nice`; a line under `"Benefits"` → `benefits`; a first paragraph with no heading → `about`; every `source=="auto"`.
  - `test_seed_skills_train_only_and_ambiguous`: `seed_skills` on train cases holding `Node.js`/`NodeJS` for `nodejs` and `Go` for `go` → `{"nodejs": {"aliases": ["Node.js","NodeJS"], "ambiguous_aliases": []}, "go": {"aliases": ["Go"], "ambiguous_aliases": ["Go"]}}`.
  - `test_prepare_jobs_end_to_end(tmp_path)`: 30 cases written with `write_cases` → `prepare_jobs(..., eval_size=6)` writes all 4 files; both datasets load with `load_document_dataset`; `split_issues == []`; `report.train + report.eval == 30`.
  - `test_cli_prepare_jobs(tmp_path, capsys)`: `main(["prepare-jobs", "--cases", ..., "--out", ..., "--eval-size", "6"]) == 0`, and the output contains `"train"` and `"unaligned"`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/datasets/test_job_prep.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions above, the CLI branch and the `.gitignore` line.
- [ ] **Step 4: Run** `uv run pytest tests/unit/datasets -v`. Expected: PASS, including the existing `test_cli.py`. Then ruff and mypy.
- [ ] **Step 5: Verify on real data:** `uv run python -m app.datasets prepare-jobs --cases jobs/en/cases --out uses_cases/job_description`. Expected: `train 70`, `eval 24`, at most 9 unaligned requirements listed, exit 0. `git status` shows `dictionaries/skills.yaml` and does not show `en/`.
- [ ] **Step 6: Commit**
```bash
git add src/app/datasets tests/unit/datasets .gitignore uses_cases/job_description/dictionaries/skills.yaml
git commit -m "feat(datasets): prepare-jobs builds the job document dataset and skills dictionary"
```

### Task 5: Dictionary matcher

**Files:**
- Create: `src/app/documents/dictionary.py`
- Test: `tests/unit/documents/test_dictionary.py`

**Interfaces:**
- Produces (re-exported from `app.documents`):
  - `DictionaryEntry(FrozenModel)`: `code: str`, `aliases: list[str]`, `ambiguous_aliases: list[str] = []`
  - `DictionaryMatch(FrozenModel)`: `code: str`, `start: int`, `end: int`, `text: str`, `ambiguous: bool`
  - `DictionaryMatcher(entries: Sequence[DictionaryEntry])` with `from_yaml(path: Path, key: str) -> DictionaryMatcher` (reads the `{key: {code: {aliases, ambiguous_aliases}}}` layout from Task 4) and `match(text: str) -> list[DictionaryMatch]`, sorted by start.

Matching: a casefolded, exact match on alias. Whitespace inside an alias matches `\s+`. The left boundary is `(?<![A-Za-z0-9_+#.])` and the right boundary `(?![A-Za-z0-9_+#])`, so a trailing sentence period is allowed. Matches are leftmost-longest and never overlap: one compiled alternation, with aliases sorted by length in descending order. `ambiguous` is true when the matched alias is in its entry's `ambiguous_aliases`. If two codes share an alias, the first entry in file order wins.

- [ ] **Step 1: Write the failing tests:**
  - `test_aliases_and_case`: `"Node.js and nodejs."` → two `nodejs` matches, and the second has `text=="nodejs"`.
  - `test_boundaries`: `"Django"` gives no `go` match; `"C++ and C#"` with entries `cpp: [C++]`, `csharp: [C#]`, `c: [C]` → `cpp` and `csharp` only.
  - `test_dotnet_and_slash`: `".NET and CI/CD"` matches `dotnet` and `ci_cd`.
  - `test_longest_wins`: `"React Native apps"` with `react: [React]` and `react_native: [React Native]` → only `react_native`.
  - `test_ambiguous_flag`: `"Go"` with `ambiguous_aliases: [Go]` → `ambiguous is True`.
  - `test_multiword_whitespace`: `"Spring\n Boot"` matches the alias `Spring Boot`.
  - `test_from_yaml(tmp_path)`: loads the Task 4 layout.
- [ ] **Step 2: Run** `uv run pytest tests/unit/documents/test_dictionary.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `DictionaryMatcher`.
- [ ] **Step 4: Run** the tests. Expected: PASS. Then ruff and mypy.
- [ ] **Step 5: Commit** `feat(documents): exact dictionary matcher with code-aware boundaries`.

### Task 6: Field-level job scorecard

**Files:**
- Create: `src/app/evaluation/jobs.py`
- Test: `tests/unit/evaluation/test_job_scorecard.py`

**Interfaces:**
- Consumes: `DocSegment` (Task 1).
- Produces (in `app.evaluation.jobs`):
  - `LABEL_FIELDS = ("roleKind", "seniority", "sponsorship")`
  - `prf(tp: int, n_pred: int, n_gold: int) -> dict[str, float]`: `{"precision", "recall", "f1"}`, with 0.0 when undefined.
  - `score_labels(gold: Sequence[str], pred: Sequence[str | None]) -> dict[str, Any]`: keys `precision` (correct / emitted), `coverage` (emitted / total), `accuracy` (correct / total), `macro_f1` (sklearn `f1_score` over all items, abstentions mapped to `"__abstain__"`, averaged over the gold classes only) and `per_class` (`{cls: {"support", "precision", "recall"}}`).
  - `score_jobs(gold: Sequence[Mapping[str, Any]], pred: Sequence[Mapping[str, Any]]) -> dict[str, Any]`: inputs in the `expected` shape. In a prediction, a label field may be `None` (abstained), and a requirement's `kind` may be `None`.
  - `score_segments(gold: Sequence[Sequence[DocSegment]], pred: Sequence[Sequence[DocSegment]]) -> dict[str, Any]`: segments are paired by `(start, end)`; per-label `prf` and micro; a predicted `unknown` counts as abstained.

`score_jobs` output keys and definitions (summed across all documents):
- `labels.<field>`: `score_labels` for each field in `LABEL_FIELDS`.
- `requirements.codes`: `prf` over the sets of `code` per document. Coded gold items only; predicted items with no code are ignored.
- `requirements.kind`: on codes that match, `precision` = kind correct / kind emitted (non-null) and `coverage` = kind emitted / matched.
- `requirements.groups`: `prf` over sets of `(frozenset(member codes), min)` per document, built from `requirements[].group` and `groups[]`.
- `requirements.uncoded_recall`: share of gold uncoded requirement texts (casefolded) that appear among predicted texts.
- `openings.arrangements`: `prf` over the sets of arrangements per document, excluding `unstated`.
- `openings.places`: `prf` over sets of place keys: `("worldwide",)`, `("country", code)`, `("region", name.casefold())` and `("city", name.casefold(), countryCode)`.
- `openings.strictness`: `prf` over the sets of `placeStrictness` per document, excluding `unstated`.
- `years`, `salary`, `contract_months`: exact match of `yearsRequired` (`min`, `max`), `salary` (`min`, `max`, `currency`, `period`) and `contractMonths`. A value counts as present when it is not `None` (and, for years, when `min` is not `None`). tp = both present and equal; n_pred = predicted present; n_gold = gold present.
- `required_languages`: `prf` over the sets of `requiredLanguages` items, using their JSON-serialized form.

- [ ] **Step 1: Write the failing tests:**
  - `test_abstain_lowers_coverage_not_precision`: gold `["senior","mid"]` and pred `["senior", None]` → `precision==1.0`, `coverage==0.5`, `accuracy==0.5`.
  - `test_wrong_label_lowers_precision`: pred `["mid","mid"]` → `precision==0.5`.
  - `test_unseen_class_in_support`: gold `["devrel"]` and pred `[None]` → `per_class["devrel"]["support"]==1`.
  - `test_requirement_codes_and_kind`: gold codes `{nodejs:must, sql:nice}` and pred `{nodejs:must, aws:None}` → codes `precision==0.5`, `recall==0.5`; kind `precision==1.0`, `coverage==1.0`.
  - `test_uncoded_excluded_from_codes`: a gold item with `code=None` changes neither the codes precision nor the recall.
  - `test_empty_gold_counts_false_positives`: gold `requirements=[]` and `yearsRequired=None` with pred 1 requirement and years `{min:3,max:None}` → codes `precision==0.0`, years `precision==0.0`, years `recall==0.0`.
  - `test_unstated_arrangement_ignored`: gold `["unstated"]` and pred `["remote"]` → arrangements `precision == 0.0` (one false positive) and `recall == 0.0` (no gold), with no exception. Gold `["unstated","remote"]` and pred `["remote"]` → `precision == recall == 1.0`.
  - `test_segments_unknown_is_abstain`: gold `req_must` and pred `unknown` → `req_must` recall 0 with no false positive for `unknown`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/evaluation/test_job_scorecard.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions in `src/app/evaluation/jobs.py`.
- [ ] **Step 4: Run** the tests. Expected: PASS. Then ruff and mypy.
- [ ] **Step 5: Commit** `feat(evaluation): precision-first field-level job scorecard`.

### Task 7: TF-IDF baseline runner and recorded numbers

**Files:**
- Create: `src/app/evaluation/jobs_baseline.py`
- Create: `docs/data/2026-12-02-job-baseline.md` (after the real run)
- Test: `tests/unit/evaluation/test_job_baseline.py`

**Interfaces:**
- Consumes: `load_document_dataset`, `DocSegment` (Task 1); `segment` (Task 2); `DictionaryMatcher` (Task 5); `score_jobs`, `score_segments` (Task 6); `TextClassifier` (`app.classification.model`); `DEFAULT_THRESHOLDS` (`app.evaluation.calibration`).
- Produces (in `app.evaluation.jobs_baseline`):
  - `pick_threshold(probs: Sequence[float], correct: Sequence[bool], target: float, grid: Sequence[float] = DEFAULT_THRESHOLDS) -> float | None`: the lowest threshold in the grid where at least 1 item is emitted and precision ≥ `target`; `None` means always abstain.
  - `cv_threshold(texts: Sequence[str], labels: Sequence[str], target: float, folds: int = 5, seed: int = 0) -> float | None`: out-of-fold top-1 probabilities from `TextClassifier`, then `pick_threshold`. Uses `StratifiedKFold` when every class has at least `folds` members, otherwise `KFold(shuffle=True, random_state=seed)`. A fold whose training part has fewer than 2 labels is skipped.
  - `run_baseline(root: Path, target_precision: float = 0.90) -> dict[str, Any]` returns `{"jobs": score_jobs(...), "segments": score_segments(...), "thresholds": {...}, "train": n, "eval": n}`.
  - `main(argv: Sequence[str] | None = None) -> int`: `python -m app.evaluation.jobs_baseline --root uses_cases/job_description --out artifacts/job_description/baseline/metrics.json`. Writes the JSON and prints a precision / recall-or-coverage table per field.

Baseline predictions per eval document:
- **Labels** (`role_kind→roleKind`, `seniority`, `sponsorship`): a `TextClassifier` fit on `title + "\n" + text`. The top-1 label is emitted only when its probability ≥ its CV threshold; otherwise `None`. If fitting raises `ValueError` (fewer than 2 classes), the label is always `None`.
- **Segments:** a `TextClassifier` fit on `f"{heading or ''} | {segment text}"` using the auto labels from train. Eval segments are the gold segment spans, each looked up in `segment(text)` to get its heading. A label below its CV threshold becomes `unknown`.
- **Requirements:** `DictionaryMatcher.from_yaml(root / "dictionaries/skills.yaml", "skills")` is run over the text and the title.
  - Kind comes from the predicted segment label: `{"req_main":"main","req_must":"must","req_nice":"nice"}`, otherwise `None`. Title matches get kind `"main"`.
  - An ambiguous match is dropped unless its segment's predicted label starts with `req_` (or it is in the title).
  - Results are de-duplicated by code, keeping the first match with a non-null kind.
- **Everything else abstains:** `openings=[]`, `groups=[]`, `yearsRequired=None`, `salary=None`, `contractMonths=None`, `requiredLanguages=[]`.

- [ ] **Step 1: Write the failing tests:**
  - `test_pick_threshold_lowest_meeting_target`: probs `[0.9,0.8,0.6,0.4]` and correct `[T,T,F,T]` with target `1.0`, on the default grid (0.20…0.90 in steps of 0.05) → `0.65`.
  - `test_pick_threshold_none_when_unreachable`: all incorrect → `None`.
  - `test_run_baseline_on_synthetic_dataset(tmp_path)`: build 24 cases with `make_case`. Two role kinds alternate. Bullets contain `Python` (must, under `Requirements`) or `Docker` (nice, under `Nice to have`). One eval case uses a role kind absent from train. Run `prepare_jobs(eval_size=6)`, then `run_baseline` → keys `jobs`, `segments`, `thresholds`; `jobs["requirements"]["codes"]["precision"] ≥ 0.9`; no exception for the unseen role kind; `jobs["years"]["precision"] == 0.0` (abstained).
  - `test_main_writes_metrics(tmp_path)`: same data → `main([...]) == 0`, and the output file contains `"requirements"`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/evaluation/test_job_baseline.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the functions above.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: the whole unit suite passes. Then ruff and mypy.
- [ ] **Step 5: Verify on real data:** `uv run python -m app.evaluation.jobs_baseline --root uses_cases/job_description --out artifacts/job_description/baseline/metrics.json`. Expected: exit 0 and a table for every field.
- [ ] **Step 6: Record** `docs/data/2026-12-02-job-baseline.md`, containing:
  - the command;
  - the dataset sizes and unaligned count from `prep_report.json`;
  - the per-field precision / recall-or-coverage table;
  - the gap to each spec target;
  - three observations to carry into J3/J4.
  
  Copy the numbers from the run; do not round them up.
- [ ] **Step 7: Commit**
```bash
git add src/app/evaluation/jobs_baseline.py tests/unit/evaluation/test_job_baseline.py docs/data/2026-12-02-job-baseline.md
git commit -m "feat(evaluation): TF-IDF job baseline with precision-calibrated abstention"
```

---

**Next plans (not in this one):** J2 generic ontology (`segments`, trainable `labels`, `input_fields`, `def.yaml` for `job_description`, the hiring intent dataset from `jobs/en/cases.json`), J3 `EncoderClassifier`, J4 rule extractors and assembler, then J5–J7 as listed in the spec roadmap.
