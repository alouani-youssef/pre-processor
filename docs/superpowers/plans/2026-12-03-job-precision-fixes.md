# Job Extraction Precision Fixes Implementation Plan

> **Status (2026-12-03): superseded.** Executed, then the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An honest scorecard and a stronger rule-and-dictionary baseline: skills only from requirement lines, strict generic aliases, train-gated title rules.

**Architecture:** Changes stay in the existing modules:
- `app.evaluation.jobs`: the scorecard
- `app.documents.dictionary`: exact-case flag on matches
- `app.datasets.jobs`: alias seeding
- `app.evaluation.jobs_baseline`: emission rules and rule-first labels

One new generic module, `app.documents.rules`, holds train-gated keyword rules.

**Tech Stack:** Python 3.12, Pydantic v2, PyYAML, pytest. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-03-job-precision-fixes-design.md`, which builds on `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md`.

## Global Constraints

- Branch `feature/job-precision` from `develop`. Don't touch `ui/`. Commit messages have no co-author trailers and no mention of Claude.
- Precision target 0.90. Rules need at least 2 train firings and precision ≥ 0.90 on train to stay on.
- Skills are emitted from segment labels `req_main`, `req_must`, `req_nice`, `responsibilities` and `unknown` (kind `null`), and from the title (kind `main`). Any other label drops them.
- Generic ambiguous words, added to `AMBIGUOUS_ALIASES`: `agents`, `agent`, `llm`, `llms`, `rest`, `evaluation`, `evals`, `lambda`.
- Seeded aliases with more than 3 words or containing ` / ` are dropped.
- Unit tests never read `jobs/`. Real-data runs are verification steps.

## Review Focus

1. **A title rule that fires on both of two disagreeing gold labels.** It must be disabled, never kept at the majority. Pinned in Task 3.
2. **An ambiguous alias in lower case inside a requirement line** ("rest of the stack"). It must not count. Pinned in Task 4.
3. **A code whose aliases are all dropped by the phrase filter.** The code disappears from the dictionary without a crash. Pinned in Task 2.
4. **Gold label `None`** (missing in `expected`). It is excluded from support, never scored as a class. Pinned in Task 1.
5. **A predicted segment span that matches no gold span.** It is counted as a false positive for its label. Pinned in Task 1.

---

### Task 1: Scorecard honesty fixes

**Files:** Modify `src/app/evaluation/jobs.py` and `src/app/datasets/jobs.py` (the `labels` field drops `None` values). Test: `tests/unit/evaluation/test_job_scorecard.py`, `tests/unit/datasets/test_job_prep.py`.

**Interfaces:**
- `score_labels` gains the keys `precision_informative` and `coverage_informative`. They are computed over the items whose gold or predicted value is not `"unstated"`: precision over emitted non-`unstated` predictions, coverage = emitted non-`unstated` / gold non-`unstated`.
- `score_labels(gold: Sequence[str | None], ...)`: items with a `None` gold value are skipped.
- `score_jobs` → `requirements.uncoded`: `prf` over casefolded texts. Gold items are the uncoded gold texts; predicted items are the predicted requirements with `code is None`. `uncoded_recall` stays and equals that recall.
- Years are present when `min` or `max` is non-null. A salary is present when any of `min`, `max`, `currency`, `period` is non-null.
- `score_segments`: a predicted span that is not a gold span adds 1 to `n_pred[label]` and to the emitted count.

- [ ] Write failing tests:
  - `test_partial_years_counts_as_emitted`: pred `{min: None, max: 5}`, gold `None` → `precision == 0.0`, and `n_pred` counted (the f1 stays 0 without error).
  - `test_all_null_gold_salary_is_absent`: gold salary with every field null and pred `None` → `recall == 0.0` and no false negative. Assert `precision == recall == 0.0`, and that pred salary `{min:1,...}` gives `precision == 0.0`.
  - `test_uncoded_text_scored`: gold uncoded `Kafka`, pred uncoded `Kafka` and `Foo` → `uncoded` `precision == 0.5`, `recall == 1.0`.
  - `test_unmatched_predicted_span_is_false_positive`: gold `[(0,5,about)]`, pred `[(0,5,about),(6,9,req_must)]` → `req_must` precision `0.0`; `micro` precision `0.5`.
  - `test_informative_excludes_unstated`: gold `["unstated","unstated","senior"]`, pred `["unstated","unstated","mid"]` → `precision ≈ 0.667`, `precision_informative == 0.0`.
  - `test_none_gold_label_skipped`: gold `[None, "senior"]`, pred `["x","senior"]` → `precision == 1.0`, and `per_class` has no `"None"`.
  - In `test_job_prep.py`, `test_missing_label_not_stored`: a case with `sponsorship=None` → `"sponsorship" not in example.labels`.
- [ ] Run them and see them fail. Implement. Run `uv run pytest tests/unit/evaluation tests/unit/datasets -q`, then ruff and mypy on the changed files. Commit `fix(evaluation): honest job scorecard for partial values, uncoded texts and unstated`.

### Task 2: Exact-case matches and alias seeding

**Files:** Modify `src/app/documents/dictionary.py` and `src/app/datasets/jobs.py`. Test: `tests/unit/documents/test_dictionary.py`, `tests/unit/datasets/test_job_prep.py`.

**Interfaces:**
- `DictionaryMatch` gains `exact_case: bool`: whether the matched text equals one of the entry's aliases character for character, after whitespace normalization.
- `AMBIGUOUS_ALIASES` gains the generic words listed in Global Constraints.
- `seed_skills` drops aliases longer than 3 words or containing ` / `, and drops codes left with no alias.

- [ ] Write failing tests:
  - `test_exact_case_flag`: alias `REST`. `"REST APIs"` → `exact_case True`; `"rest of it"` → `exact_case False`.
  - `test_seed_drops_phrase_aliases`: texts `React / Next.js`, `Back-end services in Go` and `Next.js` for code `nextjs`, plus `Back-end services in Go` alone for code `go_backend` → `nextjs` keeps only `Next.js`, and `go_backend` is absent.
  - `test_generic_words_are_ambiguous`: `seed_skills` with alias `REST` for `rest` → `ambiguous_aliases == ["REST"]`.
- [ ] Run them and see them fail. Implement. Re-run `prepare-jobs` on real data (the expected number of train codes may drop; record it). Run the tests, ruff and mypy. Commit `feat(dictionary): exact-case flag; stricter alias seeding`, including the regenerated `skills.yaml`.

### Task 3: Train-gated keyword rules

**Files:** Create `src/app/documents/rules.py` and export it from `app.documents`. Create `uses_cases/job_description/dictionaries/title_rules.yaml`. Test: `tests/unit/documents/test_rules.py`.

**Interfaces:**
- `KeywordRule(FrozenModel)`: `pattern: str`, `value: str`. The pattern is compiled case-insensitively.
- `KeywordRules(rules: Sequence[KeywordRule])`:
  - `fit(texts: Sequence[str], gold: Sequence[str], target: float = 0.90, min_support: int = 2) -> dict[str, dict[str, Any]]` evaluates each rule independently (`{pattern: {"fired", "precision", "enabled"}}`) and keeps only the enabled ones.
  - `predict(text: str) -> str | None` applies the first enabled rule that fires.
  - `from_yaml(path: Path, key: str) -> KeywordRules` reads `{key: [{pattern, value}, ...]}`.
- `title_rules.yaml` has two keys:
  - `seniority`, in this order: `\bstaff\b(?!.*\bsenior\b)` → staff; `\b(senior|sr\.?)\b` → senior; `\bprincipal\b` → principal; `\blead\b` → lead; `\b(junior|jr\.?)\b` → junior; `\b(mid|mid-level|intermediate)\b|\bII\b` → mid.
  - `role_kind`: `[$€£]\s?\d+\s?/\s?hr` → ai_training; `\bmanual qa\b` → qa_manual; `\bdevrel\b|developer advocate` → devrel; `\bdevops\b` → devops_engineer; `\bsite reliability\b|\bSRE\b` → site_reliability_engineer; `\bplatform engineer\b` → platform_engineer; `\bmobile\b|\bios\b|\bandroid\b|react native` → mobile_engineer; `\bseo\b` → seo_marketing_web; `\bdesign engineer\b` → ux_engineering; `\bdata engineer\b` → data_engineer; `\b(ai|ml|machine learning) engineer\b` → ai_engineer; `full[\s-]?stack` → fullstack_engineer; `\bfront[\s-]?end\b` → frontend_engineer; `\bback[\s-]?end\b` → backend_engineer.

- [ ] Write failing tests:
  - `test_first_enabled_rule_wins`
  - `test_rule_below_target_is_disabled`: the pattern fires on `[a, b]` gold → precision 0.5 → disabled, and `predict` returns `None`.
  - `test_rule_needs_min_support`: one firing → disabled.
  - `test_from_yaml(tmp_path)`
  - `test_title_rules_file_loads`: the real `title_rules.yaml` parses, with both keys present.
- [ ] Run them and see them fail. Implement. Run the tests, ruff and mypy. Commit `feat(documents): train-gated keyword rules; job title rules`.

### Task 4: Baseline emission rules and rule-first labels

**Files:** Modify `src/app/evaluation/jobs_baseline.py`. Test: `tests/unit/evaluation/test_job_baseline.py`.

**Interfaces:**
- `EMIT_FROM = {"req_main", "req_must", "req_nice", "responsibilities", "unknown"}`.
- `_requirements` drops matches whose predicted segment label is not in `EMIT_FROM`. An ambiguous match counts only when `exact_case` is true and its label starts with `req_` (title matches count when `exact_case` is true). Kind is `None` for `responsibilities` and `unknown`.
- `run_baseline` loads `title_rules.yaml` when present and fits each label's rules on the train titles. Prediction is the rule if it fires, else the calibrated classifier. The result adds `"rules": {label: fit report}`.

- [ ] Write failing tests:
  - `test_skills_not_emitted_from_about`: a direct `_requirements` call with segments labelled `about` → `[]`.
  - `test_ambiguous_lowercase_dropped`: `"rest of the stack"` on a `req_must` segment, alias `REST` ambiguous → `[]`, while `"REST APIs"` → one requirement.
  - `test_title_rule_wins`: a synthetic dataset where every title contains `Senior`, with gold `senior` → seniority coverage on eval `== 1.0` and precision `== 1.0`.
- [ ] Run them and see them fail. Implement. Run `uv run pytest -q --ignore=tests/unit/registry/test_registry.py`: the 9 pre-existing failures only.
- [ ] Re-run the baseline on real data. Write `docs/data/2026-12-03-job-precision.md` with before/after per field (before = the J1 numbers in `docs/data/2026-12-02-job-baseline.md`), the rule fit report (which rules are enabled), and remaining gaps. Commit `feat(evaluation): emit skills from requirement lines; title rules before classifiers`.
