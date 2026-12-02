# Training and Evaluation Data Improvement Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve training coverage and add more discriminating evaluation examples across reservation management (EN/FR/AR) and complaint management (EN).

**Architecture:** Edit only the existing YAML datasets, preserving each ontology and annotation schema. Add training examples that target weaker intent/slot coverage, and add evaluation examples that exercise harder phrasing and intent boundaries. Bump each edited dataset's version and use the repository dataset validator for final validation.

**Tech Stack:** YAML, Python `uv` dataset CLI, existing annotation guidelines.

**Spec:** `docs/superpowers/specs/2026-12-02-training-and-evaluation-data-design.md`

## Global Constraints

- No classifier, extractor, schema, or evaluation-code changes.
- No new intents or entity types.
- Every span must exactly match its source text, use exclusive end offsets, and not overlap another span.
- Relative dates must resolve against the file's declared reference time and timezone.
- Evaluation text must not be a rewrite of a training example.
- Preserve existing intent/entity names and dataset metadata; increment dataset versions for changed files.
- Validate edited datasets; do not train models as part of this data-only change.

## Review Focus

- Corrected or negated values should annotate only the final intended value; review each such new example manually.
- Intent lookalikes (status vs availability, cancellation policy vs cancellation request, feedback inquiry vs feedback submission) should carry the intended label and only relevant entities.
- Relative dates and times must have defensible normalization or omit normalization when vague.
- Multilingual spans must use Unicode code-point offsets against the decoded YAML text, including accents and Arabic script.
- Examples with incidental numbers, names, dates, and contact details must not label distractors as task-relevant entities.

---

## File Map

- Modify `uses_cases/reservation_management/en/train.yaml` and `eval.yaml`: English reservation training/evaluation examples and dataset versions.
- Modify `uses_cases/reservation_management/fr/train.yaml` and `eval.yaml`: French reservation training/evaluation examples and dataset versions.
- Modify `uses_cases/reservation_management/ar/train.yaml` and `eval.yaml`: Arabic reservation training/evaluation examples and dataset versions.
- Modify `uses_cases/complaint_management/en/train.yaml` and `eval.yaml`: English complaint and `none` training/evaluation examples and dataset versions.
- Read `docs/annotation-guidelines.md` and the matching `def.yaml` files as annotation references; do not modify them.

### Task 1: Improve English reservation datasets

**Files:**
- Modify: `uses_cases/reservation_management/en/train.yaml`
- Modify: `uses_cases/reservation_management/en/eval.yaml`
- Read: `uses_cases/reservation_management/def.yaml`
- Read: `docs/annotation-guidelines.md`

- [ ] Add 4 varied training examples for each of the 11 existing intents, prioritizing less-covered intents and slots; assign unused `RES` IDs.
- [ ] Add 2 challenging evaluation examples for each of the 11 intents; assign unused `EVAL` IDs and ensure none paraphrases a new or existing training example.
- [ ] Annotate exact spans/labels and normalized values; specifically cover corrections, negation, distractor facts, missing optional details, and intent boundaries.
- [ ] Increment the `version` in both edited datasets by one patch level (1.7 → 1.8).
- [ ] Inspect every added span with `text[start:end] == value` and check for overlap; compare the new train and eval text for near-duplicates.

### Task 2: Improve French reservation datasets

**Files:**
- Modify: `uses_cases/reservation_management/fr/train.yaml`
- Modify: `uses_cases/reservation_management/fr/eval.yaml`
- Read: `uses_cases/reservation_management/def.yaml`
- Read: `docs/annotation-guidelines.md`

- [ ] Add 4 varied training examples for each of the 11 existing intents, prioritizing less-covered intents and slots; assign unused `FR` IDs.
- [ ] Add 2 challenging evaluation examples for each of the 11 intents; assign unused `FREVAL` IDs and ensure none paraphrases a new or existing training example.
- [ ] Write idiomatic French examples and annotate exact Unicode spans, labels, and normalized values, including corrections, negation, distractor facts, missing details, and intent boundaries.
- [ ] Increment the `version` in both edited datasets by one patch level (1.7 → 1.8).
- [ ] Inspect every added span with `text[start:end] == value` and check for overlap; compare the new train and eval text for near-duplicates.

### Task 3: Improve Arabic reservation datasets

**Files:**
- Modify: `uses_cases/reservation_management/ar/train.yaml`
- Modify: `uses_cases/reservation_management/ar/eval.yaml`
- Read: `uses_cases/reservation_management/def.yaml`
- Read: `docs/annotation-guidelines.md`

- [ ] Add 4 varied training examples for each of the 11 existing intents, prioritizing less-covered intents and slots; assign unused `AR` IDs.
- [ ] Add 2 challenging evaluation examples for each of the 10 existing eval intents; assign unused `AREVAL` IDs and ensure none paraphrases a new or existing training example.
- [ ] Use natural Arabic/Darija forms already represented by the dataset and annotate exact Unicode spans, labels, and normalized values, including corrections, negation, distractor facts, missing details, and intent boundaries.
- [ ] Increment the `version` in both edited datasets by one patch level (1.4 → 1.5).
- [ ] Inspect every added span with `text[start:end] == value` and check for overlap; compare the new train and eval text for near-duplicates.

### Task 4: Improve complaint management datasets

**Files:**
- Modify: `uses_cases/complaint_management/en/train.yaml`
- Modify: `uses_cases/complaint_management/en/eval.yaml`
- Read: `uses_cases/complaint_management/def.yaml`
- Read: `docs/annotation-guidelines.md`

- [ ] Add 20 training examples, balancing varied direct/indirect complaint submissions with clear `none` examples; assign unused `CMP` IDs.
- [ ] Add 12 evaluation examples split evenly between `complaint.submit` and `none`; assign unused `CMPEVAL` IDs.
- [ ] Vary chronology, multiple symptoms, subtle dissatisfaction, incidental details, and mentions of complaints that are not themselves a complaint submission; annotate only the entities declared by the complaint ontology.
- [ ] Increment the `version` in both edited datasets (1.0 → 1.1).
- [ ] Inspect every added span with `text[start:end] == value` and check for overlap; compare new train/eval text for near-duplicates.

### Task 5: Validate the complete dataset change

**Files:**
- Read: all eight edited dataset files and both `def.yaml` files.

- [ ] Run `uv run python -m app.datasets validate --use-case uses_cases/reservation_management/def.yaml` and resolve any reported schema, annotation, duplicate, or train/eval overlap errors.
- [ ] Run `uv run python -m app.datasets validate --use-case uses_cases/complaint_management/def.yaml` and resolve any reported schema, annotation, duplicate, or train/eval overlap errors.
- [ ] Review per-intent/per-slot counts and confirm all intended new examples are present in their correct split and language.
- [ ] Report changed files, example counts, validation results, and any limitation in the final summary.
