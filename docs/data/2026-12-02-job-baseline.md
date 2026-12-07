# Job extraction: TF-IDF baseline (J1)

> **Status (2026-12-03): historical.** The commands below no longer exist (the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`). The numbers come from 24 eval postings with auto-labelled segment gold; do not use them to compare models.

Spec: `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md`

```bash
uv run python -m app.datasets prepare-jobs --cases jobs/en/cases --out uses_cases/job_description
uv run python -m app.evaluation.jobs_baseline --root uses_cases/job_description \
    --out artifacts/job_description/baseline/metrics.json
```

## Data

- 94 English postings, split **70 train / 24 eval**. 91 groups: postings from the same
  employer (BairesDev ×3, Deel ×2) share their intro and stay on one side.
- Skills dictionary: **85 codes**, seeded from train only. 4 eval codes are absent from it
  (`dbt`, `design_systems`, `nginx`, `vitest`).
- 9 of 783 requirements do not occur in their posting and have no span (e.g. "cloud
  platforms", "Serverless on AWS", "REST APIs").
- Segment labels are automatic (`source: auto`) and have not been reviewed yet. A line is a
  heading only with a trailing `:`/`?` or in title case, so short requirement lines without a
  bullet stay content (1 of 774 aligned requirements now falls in a heading, down from 21).

## Results on the 24 eval postings (target precision 0.90)

| Field | Precision | Recall / coverage | Spec target |
|---|---|---|---|
| role_kind | 0.833 | 0.250 coverage | P ≥ 0.90, coverage ≥ 0.60 |
| seniority | 1.000 | 0.042 coverage | P ≥ 0.90, coverage ≥ 0.60 |
| sponsorship | 0.958 | 1.000 coverage | (always `unstated`: the majority class) |
| requirement codes | 0.747 | 0.943 recall | P ≥ 0.95, R ≥ 0.75 |
| requirement kind | 0.808 | 0.630 coverage | P ≥ 0.90 |
| requirement groups | 0.000 | 0.000 | — (abstains) |
| segments (micro) | 0.885 | 0.678 coverage | — |
| arrangements, places, strictness | 0.000 | 0.000 | P ≥ 0.90, R ≥ 0.70 (abstains) |
| years, salary, contract months | 0.000 | 0.000 | P ≥ 0.95, R ≥ 0.70 (abstains) |
| required languages | 0.000 | 0.000 | (abstains) |

CV thresholds (grouped folds: lines by posting, postings by near-duplicate group): role_kind
0.35, seniority 0.70, sponsorship 0.20, segments 0.70.
Uncoded requirement recall: 0.000 (out of scope in phase 1).

## Observations for J3 / J4

1. **Most skill false positives come from company text, not requirements.** Of 57 false
   matches in eval, 32 sit in `about` segments, against only 6 true matches there.
   Emitting skills only from `req_*` / `responsibilities` segments (plus the title) would
   cut most of them. That makes the segment classifier the lever for requirement precision.
2. **Generic aliases are noisy.** The top false codes are `agents` (7), `llm` (4), `rest` (4),
   `ci_cd`, `microservices` and `evals` (3 each). Their aliases need `ambiguous_aliases` or
   context patterns in the dictionary, not a model.
3. **TF-IDF cannot carry the document labels.** At 0.90 target precision it answers
   seniority for 1 posting in 24 and role kind for 6 (5 correct). Sponsorship looks good only
   because it always says `unstated`. This is the gap the encoder (J3) and the title rules
   for role and seniority have to close.

Note: in eval, the gold segment labels are automatic and derived from the gold
requirements, so the segment score is optimistic until the labels are reviewed in Studio (J6).
