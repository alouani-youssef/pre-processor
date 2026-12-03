# J3: Encoder Classifier Implementation Plan

> **Status (2026-12-03):** Tasks 1–2 and SetFit mode delivered (`app.classification.encoder`); SetFit was reimplemented on sentence-transformers and trains on CPU (the `setfit` package is not used). The J3 report was not written, and the job baseline it compared against was removed with the other job-specific modules.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pretrained sentence-encoder classifier (`BAAI/bge-small-en-v1.5`) behind the `TextClassifier` interface, measured against TF-IDF on the job eval for document labels and segment labels.

**Architecture:** `app.classification.encoder` provides `EncoderClassifier`, which has the same `fit` / `predict_proba` / `labels` / `save` / `load` surface as `TextClassifier`.
- **Default mode `frozen`:** cached sentence embeddings plus a logistic-regression head. It's fast and deterministic, and cross-validation reuses the cached embeddings.
- **Mode `setfit`:** a contrastive fine-tune of the encoder (SetFit method) before the head, with a cap on the number of pairs.
- **Encoder access:** through an injectable `Encoder` protocol (`encode(texts) -> ndarray`), so unit tests use a fake encoder and never download a model.
- **Baseline runner:** `jobs_baseline` gains `--classifier tfidf|encoder|setfit` and reports both side by side.

**Tech Stack:** Python 3.12, torch 2.11.0, sentence-transformers 6.3.0, setfit 1.2.0 (all resolved for py3.12 / arm64 with the existing numpy 2.5.5 and scikit-learn 1.9.1 pins), scikit-learn, pytest.

**Spec:** `docs/superpowers/specs/2026-12-02-job-description-extraction-design.md` ("The classifier", roadmap J3), plus `docs/data/2026-12-03-job-precision.md` (the targets J3 is aimed at).

## Global Constraints

- **Order:** J3 is implemented before J2. Neither depends on the other, and J3 is measurable now in the job runner. Serving the encoder through `/v1/parse` and training (J2/J5) stays out of this plan.
- **Branch:** `feature/j3-encoder`, stacked on `feature/job-precision`. Don't touch `ui/`. Commit messages have no co-author trailers and no mention of Claude.
- **Base model:** `BAAI/bge-small-en-v1.5`, downloaded once to `models/encoders/bge-small-en-v1.5/` (gitignored) by `uv run python -m app.classification.encoder download`. The resolved Hugging Face commit hash is recorded in `models/encoders/bge-small-en-v1.5/REVISION`. Training and inference load from that path only; no network access outside `download`.
- **Embeddings:** L2-normalized, batch size 64, `max_seq_length` 512. Inputs longer than that are truncated by the tokenizer.
- **Head:** `LogisticRegression(C=1.0, class_weight="balanced", max_iter=2000, random_state=0)`.
- **SetFit mode:** `num_iterations=5`, `batch_size=32`, 1 epoch, at most 2,000 contrastive pairs, seed 0. It is used for document labels only.
- **Device:** `torch` picks `mps` when available, else `cpu`. Results must not depend on the device beyond float noise: compare at 3 decimals.
- **Precision target** stays 0.90, using the existing grouped CV calibration (`cv_threshold`).
- **Unit tests** never download a model. They use `FakeEncoder` (hashed bag-of-words vectors). A test that needs the real model is marked `@pytest.mark.integration`.

## Review Focus

1. **An empty string or a whitespace-only segment.** It is encoded without error and classified with low confidence. Pinned in Task 1.
2. **A label set of one class in a CV fold.** The fold is skipped, as in `cv_threshold`. Pinned in Task 2.
3. **The model folder missing at fit time.** A clear error names the `download` command; no silent network call. Pinned in Task 1.
4. **A saved and reloaded classifier gives the same probabilities** to 6 decimals. Pinned in Task 1.
5. **The embedding cache returns the right vector for duplicate texts** and is not shared across different encoders. Pinned in Task 1.

---

### Task 1: Dependencies, download command, `EncoderClassifier` (frozen mode)

**Files:**
- Modify `pyproject.toml`: add `torch==2.11.0` and `sentence-transformers==6.3.0`, then `uv lock`.
- Modify `tests/unit/test_dependencies.py` to add `torch` and `sentence_transformers`.
- Create `src/app/classification/encoder.py`.
- Test: `tests/unit/classification/test_encoder.py`, plus a `FakeEncoder` in `tests/unit/classification/fake_encoder.py`.

**Interfaces:**
- `class Encoder(Protocol)`: `name: str`; `encode(texts: Sequence[str]) -> numpy.ndarray` returns shape `(n, d)`, L2-normalized.
- `class SentenceEncoder`: `__init__(path: Path)` raises `FileNotFoundError("encoder not found at <path>; run: uv run python -m app.classification.encoder download")` when the folder is missing; `name` = folder name + `@` + REVISION.
- `class CachedEncoder(Encoder)` wraps an encoder and memoizes by text. The cache is per instance.
- `class EncoderClassifier`:
  - `__init__(encoder: Encoder, mode: Literal["frozen","setfit"] = "frozen")`
  - `fit(texts, labels) -> EncoderClassifier` (raises `ValueError` with fewer than 2 labels, as `TextClassifier` does)
  - `labels` property
  - `predict_proba(text) -> list[tuple[str, float]]`, best first
  - `save(path: Path)` stores a joblib of the head, mode and encoder name
  - `load(path: Path, encoder: Encoder)` raises `ValueError` if `encoder.name` differs from the saved one
- `DEFAULT_ENCODER_DIR = Path("models/encoders/bge-small-en-v1.5")`, `DEFAULT_ENCODER_ID = "BAAI/bge-small-en-v1.5"`.
- CLI: `python -m app.classification.encoder download [--to DIR]`.

- [ ] Write failing tests:
  - `test_fit_and_predict_with_fake_encoder`: 12 texts in 2 clearly separated vocabularies → each top label is correct.
  - `test_single_label_raises`
  - `test_empty_text_is_classified`: `predict_proba("")` returns every label, and the probabilities sum to 1.
  - `test_save_load_round_trip(tmp_path)`: probabilities equal to 6 decimals.
  - `test_load_rejects_other_encoder`
  - `test_cache_memoizes_per_instance`: a counting fake encoder is called once for repeated texts; two `CachedEncoder`s don't share a cache.
  - `test_missing_model_dir_error`: the error message contains `"download"`.
  - `test_real_model_smoke` (integration): if `DEFAULT_ENCODER_DIR` exists, encode 2 texts → shape `(2, 384)`, with norms ≈ 1.
- [ ] Run them and see them fail. Implement. `uv sync`, then run the unit tests, ruff and mypy.
- [ ] Run `uv run python -m app.classification.encoder download` (network, about 130 MB) and `uv run pytest -m integration tests/unit/classification/test_encoder.py`. Expected: the smoke test passes.
- [ ] Commit `feat(classification): sentence-encoder classifier behind the TextClassifier interface`.

### Task 2: Pluggable classifier in the job baseline

**Files:** Modify `src/app/evaluation/jobs_baseline.py`. Test: `tests/unit/evaluation/test_job_baseline.py`.

**Interfaces:**
- `ClassifierFactory = Callable[[], Classifier]`, where `Classifier` is a Protocol with `fit` and `predict_proba` (`TextClassifier` and `EncoderClassifier` both satisfy it).
- `cv_threshold(..., factory: ClassifierFactory = TextClassifier)` and `_Calibrated(..., factory=...)`.
- `run_baseline(root, target_precision=0.90, factory: ClassifierFactory = TextClassifier)`. The result adds `"classifier": <name>`.
- `main` gains `--classifier {tfidf,encoder}` (default `tfidf`). `encoder` builds one `CachedEncoder(SentenceEncoder(DEFAULT_ENCODER_DIR))` shared by every factory call, so each text is embedded once per run.

- [ ] Write failing tests:
  - `test_run_baseline_with_fake_encoder(tmp_path)`: the synthetic dataset from `_prepared` with `factory=lambda: EncoderClassifier(CachedEncoder(FakeEncoder()))` → the keys are present and `result["classifier"] == "encoder"`.
  - `test_cv_threshold_uses_factory`: a counting factory is called once per non-skipped fold.
- [ ] Run them and see them fail. Implement. Run the tests, ruff and mypy.
- [ ] Run on real data:
  - `uv run python -m app.evaluation.jobs_baseline --classifier tfidf --out artifacts/job_description/j3/tfidf.json`
  - `... --classifier encoder --out artifacts/job_description/j3/encoder.json`
  
  Expected: both exit 0. Record their wall time.
- [ ] Commit `feat(evaluation): pluggable classifier in the job baseline`.

### Task 3: SetFit mode for document labels and the J3 report

**Files:**
- Modify `pyproject.toml` (add `setfit==1.2.0`) and `src/app/classification/encoder.py` (mode `setfit`).
- Modify `src/app/evaluation/jobs_baseline.py`: `--classifier setfit` uses setfit for document labels and frozen for segments.
- Create `docs/data/2026-12-03-j3-encoder.md`.
- Test: `tests/unit/classification/test_encoder.py`.

**Interfaces:**
- `EncoderClassifier(encoder, mode="setfit", model_dir: Path | None = None)`. SetFit mode needs a `SentenceEncoder` (it fine-tunes the underlying model); with any other encoder, `fit` raises `TypeError("setfit mode needs a SentenceEncoder")`.
- `save` also stores the tuned encoder under `path.parent / (path.stem + "-encoder")`.

- [ ] Write a failing test: `test_setfit_requires_sentence_encoder` (`TypeError` with `FakeEncoder`). Add `test_setfit_smoke` (integration): 8 texts / 2 labels train and predict.
- [ ] Run it and see it fail. Implement. Run the unit tests, the integration smoke test, ruff and mypy.
- [ ] Run on real data: `--classifier setfit --out artifacts/job_description/j3/setfit.json`.
- [ ] Write `docs/data/2026-12-03-j3-encoder.md`:
  - a table with tfidf / encoder / setfit for each label and segment metric (precision, coverage, informative), plus requirement codes and kind (they depend on segment labels);
  - CV thresholds and wall times;
  - which classifier to adopt per task (document labels vs segments), chosen by precision at the target, then coverage;
  - the remaining gaps against the spec targets.
- [ ] Run `uv run pytest -q --ignore=tests/unit/registry/test_registry.py` (only the 9 pre-existing failures), then commit `feat(classification): setfit mode; J3 encoder report`.
