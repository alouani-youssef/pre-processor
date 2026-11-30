# Phase 2a: Language Detection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An independent `app.language.detection` module that detects EN/FR with FastText, using masking and relative confidence.

**Architecture:**
- `LanguageDetection` is a frozen contract in `app.core.contracts.language`.
- `FastTextDetector` lives in `app.language.detection` and implements `LanguageDetector`. It takes the model path, the supported languages, the threshold, the floor and `k` as constructor arguments.
- The module imports nothing from FastAPI, settings or the ontology.

**Tech Stack:** Python 3.12, `fasttext-numpy2-wheel`, Pydantic v2, pytest. Run everything with `uv run`.

**Spec:** `docs/superpowers/specs/2026-11-30-language-detection-design.md`

## Global Constraints

- The defaults are `threshold=0.80`, `floor=0.30`, `k=5` and `supported=("en", "fr")`.
- The caller's text is never mutated. Masking produces a separate string, used only for detection.
- No imports of `fastapi`, `settings` or `app.use_cases` under `app/language/`.
- Gate: `uv run pytest -q`, `uv run ruff check .`, and `uv run mypy src tests` with only the 3 errors that already exist on `main`.
- Branch `phase-2-language-detection`. Commit messages carry no Co-authored-by trailers and no mention of Claude.

## Review Focus

1. **Text that is only digits or references** (`"4"`, `"REF-33291"`) → `uncertain`, never an exception. → Task 2 `test_masked_empty_is_uncertain`.
2. **Multi-line input** (FastText raises on `\n`) → detected normally. → Task 2 `test_newlines_are_handled`.
3. **Emoji or punctuation only** (`"👍"`, `"??"`) → `uncertain` or `unsupported`, never `detected`. → Task 2 `test_no_words_is_not_detected`.
4. **A missing model file** → `FileNotFoundError` naming the path, at construction. → Task 2 `test_missing_model_file`.
5. **A supported language that isn't the top label** (Spanish top, French second) → `unsupported`. → Task 2 `test_other_language_is_unsupported`.

---

### Task 1: `LanguageDetection` contract

**Files:**
- Modify: `src/app/core/contracts/language.py` and `src/app/core/contracts/__init__.py`
- Test: `tests/unit/core/test_contracts.py`

**Interfaces:**
- Produces:
  - `DetectionStatus = Literal["detected", "unsupported", "uncertain"]`
  - `LanguageDetection(FrozenModel)` with:
    - `status: DetectionStatus`
    - `language: LanguageCode | None = None`
    - `confidence: float | None` (ge=0, le=1, default None)
    - `candidates: list[DetectedLanguage] = []`
  - Rule: `language` is set exactly when `status == "detected"`, with the message `language must be set exactly when status is 'detected'`.
  - `LanguageDetector.detect` in `app/core/interfaces.py` now returns `LanguageDetection`.

- [ ] **Step 1: Failing tests:** `test_detection_detected_needs_language` (detected without a language raises a ValidationError matching the message), `test_detection_uncertain_has_no_language` (uncertain with `language="en"` raises), and `test_detection_round_trips` (JSON dump, then validate, gives an equal object).
- [ ] **Step 2:** `uv run pytest tests/unit/core/test_contracts.py -q`. Expected: ImportError.
- [ ] **Step 3:** Implement and export, then update the protocol's return type.
- [ ] **Step 4:** Run the gate. Expected: all tests pass.
- [ ] **Step 5:** Commit `feat(contracts): add LanguageDetection result`.

### Task 2: `FastTextDetector`

**Files:**
- Create: `src/app/language/__init__.py` and `src/app/language/detection/__init__.py` (exports `FastTextDetector` and `mask_for_detection`)
- Create: `src/app/language/detection/fasttext_detector.py`
- Test: `tests/unit/language/test_detection.py` and `tests/unit/language/test_detection_dataset.py`

**Interfaces:**
- Consumes: `LanguageDetection`, `DetectedLanguage` and `LanguageCode` from Task 1.
- Produces:
  - `mask_for_detection(text: str) -> str`: drops the whitespace tokens containing a digit or an `@`, then joins the rest with single spaces.
  - `FastTextDetector(model_path: Path, supported: Sequence[LanguageCode] = ("en", "fr"), threshold: float = 0.80, floor: float = 0.30, k: int = 5)`
  - `FastTextDetector.detect(text: str) -> LanguageDetection`, following steps 1–7 of the spec.
  - Candidates are the raw top `k`, with `__label__` stripped.

- [ ] **Step 1: Failing tests** in `test_detection.py`:
  - Masking:
    - `test_mask_drops_digits_and_emails`: `mask_for_detection("Book REF-33291 at 8:30 for john@x.com please") == "Book at for please"`
    - `test_mask_flattens_newlines`
  - With the real model, loaded once by a module-scoped fixture from `models/lid.176.ftz`:
    - `test_detects_english`: `"I would like to book a table for four"` → detected, `en`, confidence ≥ 0.8
    - `test_detects_french`: `"Je voudrais réserver une table"` → detected, `fr`
    - `test_short_french_is_detected`: `"merci"` → detected, `fr`
    - `test_references_do_not_hurt`: `"Checking in for our table tonight at 8 PM, booking REF-33291"` → detected, `en`
    - `test_other_language_is_unsupported`: `"Hola, quiero una mesa para dos"` → unsupported, language None
    - `test_masked_empty_is_uncertain`: `"REF-33291"` and `"4"` → uncertain, with `candidates == []`
    - `test_newlines_are_handled`: `"Bonjour,\nune table pour deux"` → detected, `fr`
    - `test_no_words_is_not_detected`: `"👍"` and `"??"` → status other than detected
    - `test_missing_model_file`: `FileNotFoundError` naming the path
    - `test_candidates_are_raw_top_k`: 5 candidates, sorted by descending confidence, with no `__label__` prefix
    - `test_text_is_not_mutated`: the input string is unchanged, a trivial check of the contract
  - In `test_detection_dataset.py`:
    - `test_dataset_detection_rate`: over the EN/FR train and eval files, detected with the right language ≥ 99%, and the wrong language ≤ 0.5%
- [ ] **Step 2:** `uv run pytest tests/unit/language -q`. Expected: ImportError.
- [ ] **Step 3:** Implement. Load the model once, in `__init__`. A missing file raises `FileNotFoundError(f"FastText model not found: {path}")`.
- [ ] **Step 4:** Run the gate. Expected: all tests pass.
- [ ] **Step 5:** Commit `feat(language): FastText detector with masking and relative confidence`.
