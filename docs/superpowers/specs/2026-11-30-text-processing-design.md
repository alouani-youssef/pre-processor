# Phase 2b: Normalization & tokenization — design

**Size:** small change. One independent module and its tests. The endpoints come in Phase 2c.

## Intent

Turn a message into normalized text and tokens that later layers (extractors, classifiers, the slot tagger) can use, without ever losing the original text. Every position can be traced back to the original, because entity and slot spans are reported in original offsets.

## Goals

- **An independent module**, `app.language.processing`, built the same way as `app.language.detection`.
  - It depends only on spaCy, the standard library and `app.core.contracts`. No settings, no FastAPI, no ontology.
  - The spaCy model names are passed in.
- **Normalization:** `normalize(text: str) -> NormalizedText`. The steps, in order:
  1. Unicode NFC, applied per cluster (a base character plus its combining marks). A cluster like `e` + `◌́` becomes `é`, and maps to both original characters.
  2. Curly quotes become straight ones: `’ ‘` → `'` and `“ ”` → `"`.
  3. Every run of whitespace (`str.isspace`) becomes a single space, and leading and trailing whitespace is removed.
  4. Runs of `!` or `?` become a single character.
  5. A lowercased copy is made character by character. A character whose lowercase form has a different length (`İ`) keeps its original form, so the copy has the same length and offsets.
  - **The offset map:** each normalized character records the `[start, end)` range of the original characters it came from. A collapsed run (`"!!!"`, `"   "`) maps to the whole run.
- **Tokenization:** `SpacyTokenizer(models: Mapping[LanguageCode, str])`, with `tokenize(normalized: NormalizedText, language) -> list[Token]`.
  - It loads only spaCy's tokenizer and vocabulary; the other pipeline components are excluded.
  - It tokenizes the normalized text.
  - An unsupported language raises `ValueError`.
- **Token contract:**
  - `text` and `lower`
  - `start` and `end` in **original** offsets, plus `norm_start` and `norm_end`
  - `shape`, `prefix` (first 3 characters) and `suffix` (last 3 characters)
  - `is_alpha`, `is_digit`, `is_punct`, `like_num` and `has_vector`
- **Pipeline helper:** `TextProcessor(tokenizer).process(text, language) -> ProcessedText`, which returns `original`, `normalized`, `lowered`, the `tokens`, and the offset map.

## Non-goals

- **Word-vector clusters.** Deferred to Phase 6, next to the slot tagger (owner, option B).
- Sentence segmentation, lemmatization, stemming, TF-IDF.
- Endpoints.
- Fixing the 49 dataset spans that cut through tokens. Those are annotation errors, such as a `party_size` pointing at a digit inside `REF-33214`. They are for the data work and Phase 4.

## Approaches

- **Spans per normalized character** (picked). Every normalized character carries its original `[start, end)`. Collapsed runs and NFC clusters map back exactly.
- A single index list (normalized index → original index). It is smaller, but a collapsed `"!!!"` maps back to only one character, and NFC compositions lose a character.
- Run the full spaCy pipeline. The tokens are the same, but loading is slower, and none of the extra output is used yet.

## Calls made here

- Only `!` and `?` runs are collapsed. `...` is kept as it is.
- Prefix and suffix length is 3.
- Each spaCy model loads lazily, on the first use of its language, and is cached on the tokenizer.
