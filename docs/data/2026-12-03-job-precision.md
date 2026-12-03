# Job extraction: precision fixes (before J3)

> **Status (2026-12-03): historical.** The commands below no longer exist (the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`). The numbers come from 24 eval postings with auto-labelled segment gold; do not use them to compare models.

Spec: `docs/superpowers/specs/2026-12-03-job-precision-fixes-design.md` · before = J1 report
`docs/data/2026-12-02-job-baseline.md` (after its review fixes).

```bash
uv run python -m app.datasets prepare-jobs
uv run python -m app.evaluation.jobs_baseline
```

What changed:
- Skills are emitted only from requirement and responsibility lines (or lines the segment
  model abstained on, with `kind: null`) and from the title.
- Generic aliases count only as written, capitalised (REST, LLM, Go), and only in requirement
  lines. A lower-case alias such as `agents` never counts, since it can't be told apart from
  the ordinary word.
- Phrase aliases were dropped from the dictionary.
- Train-gated title rules run before the classifiers.
- The scorecard now scores partial values, uncoded texts and spans with no gold, and reports
  labels without `unstated`.

## Before / after on the 24 eval postings (target precision 0.90)

| Field | Before P | Before R/cov | After P | After R/cov | Target |
|---|---|---|---|---|---|
| seniority | 1.000 | 0.042 | **1.000** | **0.458** | P ≥ 0.90, cov ≥ 0.60 |
| role_kind | 0.833 | 0.250 | **0.875** | **0.333** | P ≥ 0.90, cov ≥ 0.60 |
| requirement codes | 0.747 | 0.943 | **0.813** | 0.846 | P ≥ 0.95, R ≥ 0.75 |
| requirement kind | 0.808 | 0.630 | 0.808 | 0.703 | P ≥ 0.90 |
| segments (micro) | 0.885 | 0.678 | 0.885 | 0.678 | — |
| sponsorship | 0.958 | 1.000 | 0.958 | 1.000 | informative P/cov: 0.000 / 0.000 |

Seniority, without `unstated`: precision 1.000, coverage 0.611 of the postings that state a
seniority.

## Title rules enabled on train (precision ≥ 0.90, at least 2 firings)

- **seniority:** `senior|sr` (22/22) and `mid|II` (2/2).
- **role_kind:** `$/hr` → ai_training (2/2), mobile (2/2), AI/ML engineer (2/2).
- **Disabled:**
  - `full stack`: 0.83 on train. Full-stack titles are also labelled `ai_training`,
    `backend_engineer` and `ai_engineer`.
  - `staff`: 0.80.
  - `frontend`: 0.50.
  - Every rule seen only once in train.

## What is left, and why

1. **Requirement precision has a labelling ceiling.** With the *gold* segment labels, 26
   false skill matches remain, 21 of them inside requirement lines: `agents` (6), `ci_cd`,
   `microservices` (3 each) and `iac` (2). Those mentions sit in requirement lines but were
   not listed as requirements. Reaching 0.95 needs either a model that learns which mentions
   the annotators list, or reviewed annotations (J6). Rules cannot get there.
2. **Tried and reverted:** letting a requirement line's kind override the title's `main`. On
   gold segments it would fix 12 confusions, but with predicted segments kind precision fell
   from 0.808 to 0.760. The segment classifier (TF-IDF, 68% coverage) is the bottleneck.
3. **Role kind is limited by its own labels.** The gold `role_kind` is inconsistent for the
   same title wording (e.g. "Platform Engineer" → `site_reliability_engineer`, "Staff Site
   Reliability Engineer" → `platform_engineer`), so the most common rule (`full stack`)
   cannot pass the precision gate. Coverage above 0.60 needs the encoder, or a relabelling
   pass on `role_kind`.
4. **Sponsorship carries no information.** It always predicts `unstated`, which is right
   91% of the time; informative precision and coverage are both 0.

These point J3 at the segment classifier (kind and emission) and the document labels.
