# Phase 6a: Slot tagger (spaCy) — design

**Decided with the owner:** spaCy rather than a CRF, and no comparison model ("go directly to the primary implementation"). The under-annotated hard cases stay as they are for now.

## Intent

Decide which words of a message fill which slot (layer 4). Values, constraint checks and slot states are 6b.

## Model

- **spaCy `spancat_singlelabel`**: one slot label per span, with a probability score (the slot confidence).
  - Labels: every entity and role slot name that appears as a span in training (`party_size`, `previous_value`, …).
  - **Candidate spans:** every stretch of 1–16 tokens. The longest annotated span is 16 tokens (`feedback_text`); 99% are 11 tokens or fewer.
  - `allow_overlap = false`: guideline spans never overlap.
- **Encoder:** `Tok2Vec.v2`, MultiHashEmbed over NORM, PREFIX, SUFFIX, SHAPE, **plus the static word vectors** of `en_core_web_md` / `fr_core_news_md` (300-dim, copied into a blank pipeline). Then MaxoutWindowEncoder, width 96, depth 4.
- **Tokenizer:** the language's spaCy tokenizer, on the original text. All 3,792 annotated spans align with its tokens.

## Extractor clues

The tagger should know that "7 PM" is a Duckling time, or that `REF-44820` is a reference, without a custom architecture:
- Before tagging, the tokens inside an extractor entity get their `NORM` replaced by a placeholder: `__time__`, `__date__`, `__number__`, `__reference__`, `__email__`, `__phone__`, `__rating__`, `__status__`.
- The word vector and the shape still come from the word itself.
- So "7 PM" and "8:30 PM" look alike to the model, and so do all references.
- The entities come from the same two-pass extraction as at runtime: patterns and status first, then Duckling on the blanked text, then `resolve()`. **Training therefore needs Duckling running.**

## Intent

**Not an input.** The model's window cannot see a marker at the start of a long message. Instead, predicted spans are **filtered to the slots the intent defines**, as the roadmap says. The previous/new distinction comes from the context ("from … to").

## Training

- A Python training loop: `nlp.initialize`, then `nlp.update`.
- Fixed seed, dropout 0.2.
- Epochs: up to 40, stopping early on the exact-span F1 of a **development split carved from training**. The split is grouped by base sentence, so no variant of a dev sentence is trained on.
- The eval split is used only for the final report.

## Output and evaluation

- `SlotTagger.tag(text, entities, intent) -> list[TaggedSpan(slot, start, end, score)]`, in original-text offsets, filtered to the intent's slots.
- **CLI:** `uv run python -m app.slots [--language en|fr|all]`.
  - It refuses invalid datasets.
  - It writes `artifacts/<use_case>/<model_version>/slots/<lang>/model/` and `metrics.json` atomically.
  - It reports, per slot: precision, recall and F1 for **exact spans**; the same for base sentences only; and the overall micro F1.

## Non-goals (6b)

- Values from the overlapping entity, the selection rule, slot states, `modification_field` derivation.
- Word-vector clusters and per-intent taggers (6c benchmarks).
