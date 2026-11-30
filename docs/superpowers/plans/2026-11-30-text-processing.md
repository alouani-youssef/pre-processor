# Phase 2b: Text Processing Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** `app.language.processing`: normalization with a per-character offset map, spaCy tokenization in original offsets, and word features.

**Architecture:**
- The contracts `NormalizedText`, `Token` and `ProcessedText` live in `app.core.contracts.text`.
- The pure functions are in `processing/normalization.py`.
- The spaCy wrapper is in `processing/tokenization.py`.
- `processing/processor.py` composes the two.

**Tech Stack:** Python 3.12, spaCy 3.8 with `en_core_web_md` and `fr_core_news_md`, Pydantic v2, pytest.

**Spec:** `docs/superpowers/specs/2026-11-30-text-processing-design.md`

## Global Constraints

- The original text is never mutated. `ProcessedText.original` is the input, unchanged.
- No imports of `settings`, `fastapi`, `uvicorn`, `app.app` or `app.use_cases` from `app.language`. Extend `FORBIDDEN` coverage in `tests/unit/language/test_independence.py` to `app.language.processing`.
- Gate: `uv run pytest -q`, `uv run ruff check .`, and mypy with only the 3 errors that already exist on `main`.
- No Co-authored-by trailers and no mention of Claude in commits.

## Review Focus

1. **A combining accent** (`"café"`) → normalized to `"café"`, and the `é` token maps back to the original `[0, 6)`. → Task 1 `test_nfc_cluster_maps_to_both_chars`.
2. **Leading or trailing whitespace and tabs or newlines inside the text** → token offsets still slice the original to the token's text. → Task 3 `test_token_offsets_slice_original`.
3. **`"İstanbul"`** → the lowered copy keeps the same length. → Task 1 `test_lowered_same_length`.
4. **An empty or whitespace-only message** → empty normalized text and no tokens, with no exception. → Task 3 `test_blank_text`.
5. **A collapsed `"!!!"`** → its single `!` token covers the whole original run. → Task 3 `test_collapsed_run_covers_original`.

---

### Task 1: Contracts and normalization

**Files:**
- `src/app/core/contracts/text.py` and `src/app/core/contracts/__init__.py`
- `src/app/language/processing/__init__.py` and `src/app/language/processing/normalization.py`
- `tests/unit/language/test_normalization.py`

**Interfaces:**
- `CharSpan = tuple[int, int]`
- `NormalizedText(FrozenModel)`: `original: str`, `text: str`, `lowered: str`, `spans: list[CharSpan]`
  - Validator: `len(spans) == len(text) == len(lowered)`.
  - Method `to_original(start: int, end: int) -> CharSpan`, which returns `(spans[start][0], spans[end - 1][1])`. It requires `0 <= start < end <= len(text)`, and raises `ValueError` otherwise.
- `normalize(text: str) -> NormalizedText`
- Tests:
  - `test_plain_text_identity`
  - `test_whitespace_collapsed_and_stripped`: `"  a \t\n b  "` → `"a b"`, and the space maps to `(2, 7)`
  - `test_curly_quotes`
  - `test_bang_runs_collapsed`: `"merci !!!"` → `"merci !"`, and the `!` maps to `(6, 9)`
  - `test_ellipsis_kept`
  - `test_nfc_cluster_maps_to_both_chars`
  - `test_lowered_same_length`
  - `test_to_original_bounds`

### Task 2: spaCy tokenizer and features

**Files:**
- `src/app/language/processing/tokenization.py`
- `tests/unit/language/test_tokenization.py`

**Interfaces:**
- `Token(FrozenModel)`: `text`, `lower`, `start`, `end`, `norm_start`, `norm_end`, `shape`, `prefix`, `suffix`, `is_alpha`, `is_digit`, `is_punct`, `like_num`, `has_vector`
- `SpacyTokenizer(models: Mapping[str, str])`
  - `tokenize(normalized: NormalizedText, language: str) -> list[Token]`
  - An unknown language raises `ValueError("no spaCy model for language 'xx'")`.
  - Models load lazily with `spacy.load(name, exclude=[...all pipes...])`.
- Tests:
  - `test_reference_is_one_token_en`: `REF-33291`, shape `XXX-dddd`
  - `test_french_tokens`: `18h30`, `l'`
  - `test_features`: `like_num` for `"4"`, `has_vector` for `"table"`, and prefix/suffix
  - `test_unknown_language`
  - `test_model_loaded_once`

### Task 3: `TextProcessor`

**Files:**
- `src/app/language/processing/processor.py`
- `tests/unit/language/test_processor.py`
- Update `tests/unit/language/test_independence.py`

**Interfaces:**
- `ProcessedText(FrozenModel)`: `language`, `original`, `normalized: NormalizedText`, `tokens: list[Token]`
- `TextProcessor(tokenizer: SpacyTokenizer)`, with `process(text: str, language: LanguageCode) -> ProcessedText`
- Tests:
  - `test_token_offsets_slice_original`: for each token, `original[start:end]` normalizes to the token's text, on a message with a tab, a newline, a curly apostrophe and `!!!`
  - `test_blank_text`
  - `test_collapsed_run_covers_original`
  - `test_original_unchanged`
  - `test_dataset_offsets_round_trip`: across all EN/FR examples, every token's original slice is non-empty and lies inside the text
