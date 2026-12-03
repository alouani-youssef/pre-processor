# J2: Generic Document Ontology Implementation Plan

> **Status (2026-12-03):** Tasks 1–2 delivered (contracts, loader checks, `job_description/def.yaml`, training guard). Task 3 is dropped: the job baseline it rewires was removed with the other job-specific modules.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `def.yaml` can declare a document use case (input fields, segments, trainable labels with `applies_to` / `input` / `rules`, dictionaries). `job_description` gets its own `def.yaml`, and the job baseline reads its label configuration from it instead of from constants.

**Architecture:**
- **Contracts.** New optional models in `app.core.contracts.use_case`: `SegmentsDefinition`, `LabelInput`, `RulesRef`, `DictionaryRef`. `LabelDefinition` and `UseCase` gain optional fields, so every existing `def.yaml` still validates unchanged.
- **Loader.** `load_use_case` checks that the referenced files exist relative to `def.yaml`, and that each rule value is an allowed value.
- **Training guard.** A use case with `segments` is a *document* use case. The message trainer (`POST /v1/training`) refuses it until J5.
- **Baseline.** The job baseline gets its label names, label inputs, title-rule files and segment label set from the loaded `UseCase`.

**Tech Stack:** Python 3.12, pydantic v2 (`FrozenModel`), PyYAML, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md`, sections "Generic ontology additions (`def.yaml`)" and "Precision first", and roadmap row J2 ("Contracts and loader tests; no job names in engine code").

## Global Constraints

- **Branch:** `feature/j2-ontology`, stacked on `feature/j3-encoder`. Don't touch `ui/`. Commit messages have no co-author trailers and no mention of Claude.
- **No job names in engine code:**
  - `src/app/core`, `src/app/use_cases`, `src/app/training` and `src/app/api` must not contain `job_description`, `job.posting`, `role_kind` or `seniority` (training *jobs* are unrelated and stay).
  - Job-specific code stays in `app.datasets.jobs` and `app.evaluation.jobs*`.
- **Backward compatibility:** `reservation_management` and `complaint_management` load unchanged, and their `UseCase.model_dump()` gains only default-valued keys.
- **Exact `def.yaml` keys** are the builder's choice (spec), and are fixed here:
  - top level: `input_fields`, `segments: {splitter, labels}`, `dictionaries: {<name>: {file}}`;
  - per label: `applies_to`, `input: {fields, segments}`, `rules: {file, key}`, `unstated`.
- **The `slots:` assembly mapping** (list slots from dictionaries, attributes from segment labels) is J4 and not part of this plan.
- **The `job.posting` vs `none` intent training set from `jobs/en/cases.json`** (83 hiring / 39 not_hiring / 28 junk) is deferred to J5, where intent training for document use cases lands. Ruling recorded in the ledger.
- **Baseline behavior is unchanged:** after Task 3, `uv run python -m app.evaluation.jobs_baseline --out artifacts/job_description/j2/tfidf.json` must reproduce `artifacts/job_description/j3/tfidf.json`'s `jobs`, `segments` and `thresholds` exactly.

## Review Focus

1. **A rule file whose value is not in the label's `allowed_values`.** For example, `title_rules.yaml` has `principal`, which is in no posting. The loader must reject it with a message naming the label and the value, so `seniority` must declare `principal`. Pinned in Task 2.
2. **A relative path that escapes the use-case folder** (`file: ../../secrets.yaml`) or is absolute. It is rejected by the loader. Pinned in Task 2.
3. **`unstated` set but not one of `allowed_values`, or `input.segments` naming a label not in `segments.labels`.** It is a contract error. Pinned in Task 1.
4. **`POST /v1/training` for `job_description` while its `en/train.yaml` exists.** Expect 422 with a message saying document use cases are not trainable here yet, and no job record written. Pinned in Task 2.
5. **`GET /v1/use-cases`:** `job_description` is listed as valid with `trainable_languages: []`, and the other use cases are unchanged. Pinned in Task 2.

---

### Task 1: Contracts for document use cases

**Files:**
- Modify: `src/app/core/contracts/use_case.py`
- Modify: `src/app/core/contracts/__init__.py` (export the new models)
- Test: `tests/unit/core/test_use_case_schema.py`

**Interfaces:**
- Produces:
  - `SegmentsDefinition(splitter: Literal["lines"] = "lines", labels: list[str])`:
    - at least 2 labels, unique, each matching `^[a-z_]+$`;
    - `unknown` is reserved (it is the abstain value) and must not be declared.
  - `LabelInput(fields: list[str] = ["text"], segments: list[str] | None = None)`:
    - `fields` has at least 1 entry and is ordered: the classifier input is the fields joined by `"\n"`;
    - `segments` set means "only the lines with these segment labels" replace `text`.
  - `RulesRef(file: str, key: str | None = None)`: `key` defaults to the label name.
  - `DictionaryRef(file: str)`.
  - `LabelDefinition` gains:
    - `applies_to: list[str] = []` (intent names; empty = every non-`none` intent);
    - `input: LabelInput | None = None`;
    - `rules: RulesRef | None = None`;
    - `unstated: str | None = None` (the value used when the classifier abstains, or when gold is missing).
  - `UseCase` gains:
    - `input_fields: list[str] = []`, with `text` reserved (always present);
    - `segments: SegmentsDefinition | None = None`;
    - `dictionaries: dict[str, DictionaryRef] = {}`.
  - `UseCase.is_document: bool` (property: `segments is not None`).
  - `UseCase.label_input(name: str) -> LabelInput` returns the label's `input`, or `LabelInput()` when unset.

- [ ] **Step 1: Write the failing tests** in `tests/unit/core/test_use_case_schema.py`, using a minimal valid document dict `_doc()`. It has:
  - `name: d`, `version: 1`, `languages: [en]`, `intents: [{name: doc.posting}]`, `entities: []`;
  - `input_fields: [title]`;
  - `segments: {labels: [about, req_must]}`;
  - `labels: [{name: level, allowed_values: [high, unstated], unstated: unstated, applies_to: [doc.posting], input: {fields: [title, text]}, rules: {file: rules.yaml}}]`;
  - `dictionaries: {skills: {file: skills.yaml}}`.

  ```python
  def test_document_use_case_validates() -> None:
      uc = UseCase.model_validate(_doc())
      assert uc.is_document and uc.segments.labels == ["about", "req_must"]
      assert uc.label_input("level").fields == ["title", "text"]
      assert uc.labels[0].rules.key is None and uc.dictionaries["skills"].file == "skills.yaml"

  def test_message_use_case_is_not_document() -> None:  # existing shape, no new keys
      uc = UseCase.model_validate({**_doc(), "segments": None, "input_fields": [],
                                   "labels": [], "dictionaries": {}})
      assert not uc.is_document and uc.label_input  # method exists

  @pytest.mark.parametrize("patch, message", [
      ({"segments": {"labels": ["about"]}}, "at least 2"),
      ({"segments": {"labels": ["about", "unknown"]}}, "unknown"),
      ({"segments": {"labels": ["about", "about"]}}, "duplicate"),
      ({"input_fields": ["text"]}, "text"),
      (_label(unstated="maybe"), "unstated"),
      (_label(applies_to=["doc.other"]), "applies_to"),
      (_label(applies_to=["none"]), "applies_to"),
      (_label(input={"fields": ["salary"]}), "input field"),
      (_label(input={"fields": ["title"], "segments": ["benefits"]}), "segment"),
      ({"segments": None, **_label(input={"fields": ["text"], "segments": ["about"]})}, "segment"),
  ])
  def test_document_contract_errors(patch, message) -> None:
      with pytest.raises(ValidationError, match=message):
          UseCase.model_validate({**_doc(), **patch})

  def test_registered_use_cases_still_load() -> None:
      for name in ("reservation_management", "complaint_management"):
          uc = load_use_case(ROOT / "uses_cases" / name / "def.yaml")
          assert not uc.is_document
  ```

  `_label(**overrides)` returns `{"labels": [{**_doc()["labels"][0], **overrides}]}`.

- [ ] **Step 2: Run** `uv run pytest tests/unit/core/test_use_case_schema.py -q`. Expected: the new tests FAIL (attribute or validation errors); the existing tests pass.

- [ ] **Step 3: Implement.**
  - Per-model rules (uniqueness, reserved `unknown`, `unstated ∈ allowed_values`) go in each model's `model_validator`.
  - Cross-references go in `UseCase._check_references`, with error prefixes:
    - `labels.<name>.applies_to` for an unknown intent or `none`;
    - `labels.<name>.input` for an input field not in `{"text", *input_fields}`, or a segment not in `segments.labels` (including "the use case declares no segments");
    - `input_fields` for `text`.
  - `input_fields` entries match `^[a-z_]+$` and are unique.

- [ ] **Step 4: Run** `uv run pytest tests/unit/core tests/unit/use_cases -q`, then `uv run ruff check src/app/core tests/unit/core` and `uv run mypy src/app/core`. Expected: all pass.

- [ ] **Step 5: Commit** `feat(contracts): document use cases — input fields, segments, trainable label inputs and rules, dictionaries`

### Task 2: Loader file checks, `job_description/def.yaml`, training guard

**Files:**
- Modify: `src/app/use_cases/loader.py`
- Create: `uses_cases/job_description/def.yaml`
- Modify: `src/app/training/service.py` (`plan_training`) and `src/app/api/training.py` (`list_use_cases`)
- Test: `tests/unit/use_cases/test_loader.py`, `tests/unit/api/test_training_endpoint.py`

**Interfaces:**
- Consumes: Task 1 models.
- Produces:
  - `resolve_use_case_file(def_path: Path, relative: str) -> Path`, in `loader.py`. It returns the absolute path inside `def_path.parent`. It raises `UseCaseValidationError` when `relative` is absolute, or resolves outside that folder, or the file is missing.
  - `load_use_case` calls it for every `labels[].rules.file` and `dictionaries[].file`.
  - For rules, it loads the YAML and requires a list under `rules.key or label.name` whose entries have `pattern` and `value`, and whose `value`s are all in `allowed_values`. Error example: `labels.seniority.rules: value 'principal' is not an allowed value`.

`uses_cases/job_description/def.yaml` contents:
- `name: job_description`, `version: 1`, `languages: [en]`, `intents: [{name: job.posting, description: A job posting}]`, `entities: []`.
- `input_fields: [title]`.
- `segments.labels`: exactly `app.datasets.jobs.SEGMENT_LABELS` in that order (about, responsibilities, req_main, req_must, req_nice, benefits, location, compensation, apply, noise).
- `dictionaries: {skills: {file: dictionaries/skills.yaml}}`.
- `labels`, each with `applies_to: [job.posting]`, `input: {fields: [title, text]}` and `unstated: unstated` where the value exists:
  - **`role_kind`:** `rules: {file: dictionaries/title_rules.yaml}`. allowed_values are the 19 values in the data, alphabetical: ai_engineer, ai_training, backend_engineer, cloud_engineer, data_engineer, devops_engineer, devrel, frontend_engineer, fullstack_engineer, mobile_engineer, other, platform_engineer, qa_engineer, qa_manual, seo_marketing_web, site_reliability_engineer, support, tech_lead, ux_engineering. No `unstated` key on this label; abstaining yields null.
  - **`seniority`:** `rules: {file: dictionaries/title_rules.yaml}`. allowed_values: junior, mid, senior, staff, principal, lead, unstated.
  - **`sponsorship`:** no rules. allowed_values: yes, no, unstated.

- [ ] **Step 1: Write the failing tests.**

  `tests/unit/use_cases/test_loader.py`:
  ```python
  def test_job_description_def_loads() -> None:
      uc = load_use_case(ROOT / "uses_cases/job_description/def.yaml")
      assert uc.is_document and tuple(uc.segments.labels) == SEGMENT_LABELS
      assert {lb.name for lb in uc.labels} == {"role_kind", "seniority", "sponsorship"}

  def test_missing_rules_file(tmp_path) -> None:        # match "rules.yaml"
  def test_path_escaping_folder(tmp_path) -> None:      # file: ../x.yaml → match "outside"
  def test_absolute_path_rejected(tmp_path) -> None:    # match "relative"
  def test_rule_value_not_allowed(tmp_path) -> None:    # match "'principal' is not an allowed value"
  def test_rules_key_missing(tmp_path) -> None:         # rules file without the label's key → match "no rules"
  def test_missing_dictionary_file(tmp_path) -> None:   # match "skills.yaml"
  ```

  Each writes a small `def.yaml` (based on Task 1's `_doc()`, dumped with `yaml.safe_dump`) and its files into `tmp_path`, then asserts `pytest.raises(UseCaseValidationError, match=...)`.

  `tests/unit/api/test_training_endpoint.py`, following the file's existing fixtures for a temporary `use_cases_dir`:
  - `test_document_use_case_not_trainable`: copy `job_description/def.yaml` and its `dictionaries/` with an `en/train.yaml` / `en/eval.yaml` placeholder. `POST /v1/training {"use_case": "job_description"}` returns 422, the detail contains `"document use case"`, and the jobs store has no record.
  - `test_document_use_case_listed_untrainable`: `GET /v1/use-cases` returns the `job_description` entry with `valid: true` and `trainable_languages: []`.

- [ ] **Step 2: Run** `uv run pytest tests/unit/use_cases tests/unit/api/test_training_endpoint.py -q`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement.**
  - The loader checks run after `UseCase.model_validate`, with the same `UseCaseValidationError` style (`f"{path}: ..."`).
  - In `plan_training`, right after loading: `if use_case.is_document: raise TrainingError(f"{name} is a document use case; its classifiers are trained with the document trainer (not yet available through this endpoint)", 422)`.
  - In `list_use_cases`: `trainable_languages=[] if use_case.is_document else [...]`.

- [ ] **Step 4: Run** `uv run pytest tests/unit/use_cases tests/unit/api tests/unit/core -q`. Expected: no new failures beyond the pre-existing ones listed in the J3 ledger. Then run ruff and mypy on the changed files, and `grep -rnE "job_description|job\.posting|role_kind|seniority" src/app/core src/app/use_cases src/app/training src/app/api`. Expected: no new hits.

- [ ] **Step 5: Commit** `feat(use-cases): document use-case loader checks; job_description def.yaml; trainer refuses document use cases`

### Task 3: Job baseline reads its labels from `def.yaml`

**Files:**
- Modify: `src/app/evaluation/jobs_baseline.py`, `src/app/datasets/jobs.py`
- Test: `tests/unit/evaluation/test_job_baseline.py`, `tests/unit/datasets/test_job_prep.py`

**Interfaces:**
- Consumes:
  - `load_use_case`, `resolve_use_case_file` (Task 2);
  - `UseCase.label_input`, `LabelDefinition.rules/unstated/applies_to`, `UseCase.segments` (Task 1).
- Produces:
  - `run_baseline(root, ...)` loads `root / "def.yaml"`.
  - Document labels are `use_case.labels` whose `applies_to` contains `INTENT` or is empty. `LABELS` is removed.
  - The camelCase mapping to `expected` keys stays job-specific, as `EXPECTED_FIELDS = {"role_kind": "roleKind", ...}` in `app.datasets.jobs`, which replaces `LABEL_FIELDS`.
  - `_document_input(ex: DocExample, spec: LabelInput, segments: Sequence[DocSegment]) -> str`:
    - joins `spec.fields` with `"\n"` (`title` → `ex.title`, `text` → `ex.text`);
    - when `spec.segments` is set, `text` is replaced by the lines whose segment label is in `spec.segments`, joined by `"\n"`;
    - for eval, those labels come from the *predicted* segments;
    - `_document_text` is removed.
  - Title rules: `KeywordRules.from_yaml(resolve_use_case_file(def_path, rules.file), rules.key or name)`, only for labels with `rules`. The hard-coded `title_rules.yaml` path is removed.
  - Missing gold label → `label.unstated` (None means the example is skipped for that label's training), replacing the literal `"unstated"`.
  - `prepare_jobs` asserts `SEGMENT_LABELS == tuple(use_case.segments.labels)` when `def.yaml` exists, raising `ValueError("def.yaml segments differ from …")`.

- [ ] **Step 1: Write the failing tests.**
  - `test_document_input_fields_and_segments`:
    - an example with title `T` and text `"a\nb\nc"`, with segments about / req_must / about;
    - `LabelInput(fields=["title", "text"])` gives `"T\na\nb\nc"`;
    - `LabelInput(fields=["title", "text"], segments=["req_must"])` gives `"T\nb"`.
  - `test_run_baseline_uses_def_labels(tmp_path)`:
    - extend `_prepared` to write a `def.yaml` declaring only `seniority`;
    - `run_baseline` returns `thresholds` keys `{"seniority", "segments"}`.
  - `test_label_without_unstated_skips_missing_gold`: a label with `unstated: None` trains only on the examples that have it. Use a counting factory, as in the existing `test_cv_threshold_uses_factory`.
  - `test_prepare_jobs_checks_def_segments(tmp_path)`: a `def.yaml` with a different segment list raises `ValueError`.

- [ ] **Step 2: Run** `uv run pytest tests/unit/evaluation/test_job_baseline.py tests/unit/datasets/test_job_prep.py -q`. Expected: the new tests FAIL.

- [ ] **Step 3: Implement** per the Interfaces above.

- [ ] **Step 4: Run** the unit tests, ruff and mypy on the changed files. Then check that behavior is unchanged:

  ```bash
  uv run python -m app.evaluation.jobs_baseline --out artifacts/job_description/j2/tfidf.json
  uv run python -c "import json; a,b=(json.load(open(f'artifacts/job_description/{p}/tfidf.json')) for p in ('j3','j2')); assert all(a[k]==b[k] for k in ('jobs','segments','thresholds')), 'changed'"
  ```

  Expected: exit 0 and no output from the assertion.

  Then run `uv run pytest -q --ignore=tests/unit/registry/test_registry.py`. Expected: only the 9 pre-existing failures.

- [ ] **Step 5: Commit** `refactor(evaluation): job baseline takes labels, inputs and rules from def.yaml`
