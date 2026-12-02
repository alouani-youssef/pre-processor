# Phase 5: Intent and label classification — design

**Size:** small project. The data was prepared first (v1.7 / ontology v4).

## Goals

- **An independent module, `app.classification`.** It depends on scikit-learn, joblib and `app.core.contracts`, plus `app.language.processing.normalize` for the input form. No settings, FastAPI or ontology loading.
- **`TextClassifier`** (one per language, per task):
  - **input form:** the `normalize(text).lowered` copy, with every digit run replaced by `0` ("REF-33291" and "REF-55912" then look alike). The rating classifier keeps its digits, because the rating *is* the digits. *(Changed after review.)*
  - **features:** word TF-IDF (1–2-grams, `sublinear_tf`) + character TF-IDF (`char_wb`, 2–5-grams), combined.
  - **model:** `LogisticRegression(C=10, class_weight="balanced", max_iter=2000, random_state=0)`, so results are deterministic. C=10 rather than the default 1: C=1 spread probability over 11 intents (median top probability 0.41). C was not tuned on eval; cross-validation leaks, because the training set holds prefixed variants of its own sentences. A GroupKFold by base sentence is the fix, for Phase 7.
  - `fit(texts, labels)`, `predict_proba(text) -> list[(label, probability)]` sorted from most to least likely, `save(path)` / `load(path)` with joblib.
- **`IntentClassifier.predict(text) -> IntentPrediction`:** `candidates` are the top 5 intents.
  - The `intent` is **None** (unknown) when the best intent is `none`, or when its probability is below `thresholds.intent` (0.50). The engine never forces a message into an intent.
- **Label classifiers:**
  - **`policy_topic`:** one row per message, trained on the group of its first topic. Scored with any of its groups counting as correct; macro F1 is over the fixed group list. *(Changed after review: a message with two topics had been two rows with conflicting labels.)*
  - **`feedback_rating`:** a **written rating wins**, mapped with `round_half_up(value × 5 / scale)` (`app.classification.rating`); the text classifier is only the fallback when no number is stated. Both are reported. *(Changed after review: the classifier alone could not see the digits and scored the majority baseline.)*
  - **`modification_field`:** no classifier. Open decision #4: it is derived from the before/after values in Phase 6.
- **Training and evaluation CLI:** `uv run python -m app.classification [--language en|fr|all] [--out …]`.
  - Every language is validated before any is trained. Each language is trained in a temporary folder and swapped in only on success. A task with fewer than 2 classes is skipped and recorded.
  - It trains on the train split and evaluates on the eval split.
  - It writes `artifacts/<use_case>/<model_version>/classifiers/<lang>/{intent,policy_topic,feedback_rating}.joblib` and `metrics.json`.
  - It prints:
    - **intent:**
      - accuracy and macro F1 (11 classes, `none` included), with and without the `none` threshold
      - the same on **base sentences only**: 45% of the eval messages wrap another eval message ("checking in about: …"), which inflates the headline
      - per-intent precision and recall; out-of-scope rejection; in-scope false rejection; a threshold sweep
    - **labels:** accuracy and macro F1
  - It refuses to train when `python -m app.datasets validate` finds errors.

## Non-goals

- Model packages and the registry (Phase 7). Artifacts here are local files.
- Threshold calibration (Phase 7). This phase reports the effect of the configured 0.50.
- A success bar (open decision #1). The numbers are reported, not gated.
- Wiring into `/v1/parse` (Phase 8).
