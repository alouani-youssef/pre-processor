# Job extraction: precision fixes before the encoder (short design)

> **Status (2026-12-03): superseded.** The rules it introduced remain as data (`skills.yaml` ambiguous aliases, `title_rules.yaml`) and generic code (`app.documents.KeywordRules`, the matcher's exact-case flag); the job-specific modules it describes (`app.datasets.jobs` / `prepare-jobs`, `app.evaluation.jobs`, `app.evaluation.jobs_baseline`) were removed so the engine names no use case; job knowledge lives only in `uses_cases/job_description/`.

Status: approved in conversation · 2026-12-03 · builds on
`2026-12-02-job-description-extraction-design.md` and the J1 report `docs/data/2026-12-02-job-baseline.md`.

## Why

The J1 baseline misses its precision targets for reasons a better model would not fix:
- 32 of 57 false skill matches come from `about` text;
- generic aliases (`agents`, `llm`, `REST`, …) match ordinary words;
- the title states seniority, and often the role, but nothing reads it;
- the scorecard has gaps that would flatter later models.

Fix these first, so J3's encoder is measured on an honest scorecard against a stronger
baseline.

## Goals

1. **Honest scorecard.** Close the deferred review minors:
   - partial years / salary count as emitted;
   - an all-null gold salary is absent;
   - predicted uncoded requirements are scored (text precision/recall/F1);
   - predicted segment spans with no gold span count as false positives;
   - label precision and coverage are also reported excluding `unstated`;
   - missing gold labels are excluded from support, not scored as a class `None`.
2. **Skills only where requirements live.** Emit a skill only from segments labelled `req_*`
   or `responsibilities`, or from the title. A skill on an `unknown` (abstained) segment is
   emitted with `kind: null`, as the main spec says. All other labels drop it.
3. **Stricter ambiguous aliases.**
   - A generic-word list joins the ambiguous set: `agents`, `agent`, `llm`, `llms`, `rest`,
     `evaluation`, `evals`, `lambda`, `go`, `rust`, `swift`, `react`, `dart`, `r`, `c`,
     `spring`, `express`, `rails`.
   - An ambiguous alias counts only when it matches with its exact case and sits in a `req_*`
     segment or the title.
   - Seeded aliases longer than 3 words or containing ` / ` are dropped.
4. **Title rules before classifiers** (generic `KeywordRules`, configured per use case in
   `dictionaries/title_rules.yaml`).
   - Each rule is a regex → value. The first rule that fires wins, and the classifier runs
     only when no rule fires.
   - **Gated on train:** at fit time, a rule whose precision on the train titles is below the
     target (0.90), or that fires fewer than 2 times, is disabled and reported. Disagreements
     in the gold role labels can't leak in as rules.

## Non-goals

- The encoder (J3) and the general ontology (J2) come next, as separate plans.
- Reviewing auto segment labels (J6).

## Approaches

| Approach | Trade-off | Decision |
|---|---|---|
| Hand-pick role rules by reading eval | Leaks eval into the rules | Rejected |
| Rules without gating | The inconsistent gold role labels make some rules wrong | Rejected |
| Rules gated by train precision | Small train support per rule; disables what it cannot verify | **Chosen** |

## Acceptance

- Re-run the baseline and record before/after in `docs/data/2026-12-03-job-precision.md`.
- Requirement code precision rises from 0.747 without recall falling below the 0.75 floor.
- Seniority and role coverage rise at precision ≥ 0.90 on eval, or the report says why not.
