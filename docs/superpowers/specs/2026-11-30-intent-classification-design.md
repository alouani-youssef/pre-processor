# Phase 5: Intent and label classification — design

**Size:** small project. The data was prepared first (v1.7 / ontology v4).

## Goals

- **An independent module, `app.classification`.** It depends on scikit-learn, joblib and `app.core.contracts`, plus `app.language.processing.normalize` for the input form. No settings, FastAPI or ontology loading.
- **`TextClassifier`** (one per language, per task):
  - **input form:** the `normalize(text).lowered` copy, with every digit run replaced by `0`. "REF-33291" and "REF-55912" then look alike, and so do "4 people" and "6 people".
  - **features:** word TF-IDF (1–2-grams, `sublinear_tf`) + character TF-IDF (`char_wb`, 2–5-grams), combined.
  - **model:** `LogisticRegression(class_weight="balanced", max_iter=2000, random_state=0)`, so results are deterministic.
  - `fit(texts, labels)`, `predict_proba(text) -> list[(label, probability)]` sorted from most to least likely, `save(path)` / `load(path)` with joblib.
- **`IntentClassifier.predict(text) -> IntentPrediction`:** `candidates` are the top 5 intents.
  - The `intent` is **None** (unknown) when the best intent is `none`, or when its probability is below `thresholds.intent` (0.50). The engine never forces a message into an intent.
- **Label classifiers:**
  - **`policy_topic`:** trained on `policy.*` examples, predicting the **group** (ontology v4 mapping).
  - **`feedback_rating`:** trained on `feedback.submit` examples, predicting 1–5.
  - **`modification_field`:** no classifier. Open decision #4: it is derived from the before/after values in Phase 6.
- **Training and evaluation CLI:** `uv run python -m app.classification train [--language en|fr|all]`.
  - It trains on the train split and evaluates on the eval split.
  - It writes `artifacts/classifiers/<lang>/{intent,policy_topic,feedback_rating}.joblib` and `metrics.json`.
  - It prints:
    - **intent:** accuracy and macro F1, with and without the `none` threshold; per-intent precision and recall; rejection of out-of-scope messages (eval `none`); how many in-scope messages are wrongly rejected
    - **labels:** accuracy and macro F1
  - It refuses to train when `python -m app.datasets validate` finds errors.

## Non-goals

- Model packages and the registry (Phase 7). Artifacts here are local files.
- Threshold calibration (Phase 7). This phase reports the effect of the configured 0.50.
- A success bar (open decision #1). The numbers are reported, not gated.
- Wiring into `/v1/parse` (Phase 8).
