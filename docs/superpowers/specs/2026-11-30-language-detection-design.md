# Phase 2a: Language detection — design

**Size:** small change. One independent module and its tests. Normalization, tokenization and the `/v1/*` endpoints are designed separately.

## Intent

The engine detects the language itself: callers do not supply it (owner). Plain FastText with a 0.80 threshold rejects 19% of the English dataset messages, because names, booking references, times and emails dilute its confidence. This module detects EN/FR reliably on real reservation messages, and rejects other languages and unclear input explicitly. It never guesses.

## Goals

- **An independent module**, `app.language.detection` (owner).
  - It depends only on `fasttext`, the standard library and `app.core.contracts`. No FastAPI, no settings, no use-case ontology.
  - The model path, the supported languages and the thresholds are passed in.
  - It implements the existing `LanguageDetector` protocol.
- **Algorithm (option 2, owner-approved):**
  1. **Mask** for detection only: remove every whitespace-separated token containing a digit or an `@`, then collapse whitespace. Newlines become spaces (FastText rejects `\n`). The caller's text is never modified.
  2. If nothing is left after masking, the status is `uncertain` (no evidence).
  3. **Predict** the top `k = 5` labels with FastText `lid.176.ftz`.
  4. If the top label's raw probability is below `floor` (0.30), the status is `uncertain`, whatever the language.
  5. If the top label is not a supported language, the status is `unsupported`.
  *(Steps 4 and 5 swapped on owner request: "salut" was `unsupported` because FastText guessed Italian at 0.12.)*
  6. **Confidence** = the top supported language's probability ÷ the sum of the supported languages' probabilities among the top 5.
  7. If the confidence is ≥ `threshold` (0.80), the status is `detected`. Otherwise it is `uncertain`.
- **Result contract** `LanguageDetection`:
  - `status`: `detected | unsupported | uncertain`
  - `language: LanguageCode | None`, set only when the status is `detected`
  - `confidence: float | None`, the relative confidence
  - `candidates: list[DetectedLanguage]`, FastText's raw top 5, for diagnostics
- **Tests:**
  - unit tests on the masking and the decision rules
  - golden tests with the real model (EN, FR, Spanish → `unsupported`, `"REF-33291"` → `uncertain`)
  - a dataset check: at least 99% of the EN/FR train and eval messages come back `detected` with the right language, and at most 0.5% come back with the wrong language

## Non-goals

- The caller-supplied `language` override from the spec's policy. The owner says the engine detects the language itself. If an override is ever wanted, it belongs to the pipeline, not this module.
- Darija, Arabizi and code-switching detection (option 3, a vocabulary check). This is a known gap: Latin-script Darija can be detected as English.
- Endpoints, normalization, tokenization.
- Calibrating `threshold` and `floor`. That happens in Phase 7.

## Approaches

1. Spec as written: FastText's top answer with a 0.80 threshold. It rejected 192 of 1,872 messages.
2. **Mask, compare EN and FR only, plus a raw-score floor.** *Picked.* It accepted 1,864 of 1,872 messages correctly.
3. Option 2 plus a vocabulary check for Darija. Deferred.

## Calls made here

- `floor = 0.30` and `k = 5`.
- An empty masked text returns `uncertain`, never a fallback to the unmasked text.
- The model loads once, in the constructor. A missing file raises `FileNotFoundError` naming the path.
