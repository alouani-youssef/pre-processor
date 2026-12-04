# Document trainer, step 1: document labels through the API — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `POST /v1/training {"use_case": "job_description"}` trains, serves and evaluates a version whose `/v1/parse` returns the 7 calibrated document labels and their label slots, for `en` and `fr`.

**Architecture:** A document branch next to the message path at three points: `execute_training` calls a new document trainer (`app.documents.training`), the model store builds a `DocumentEngine` (`app.inference.document`) instead of `InferenceEngine`, and `evaluate_version` calls a document scorecard (`app.evaluation.documents`). Labels use the existing `EncoderClassifier` (frozen) and precision-first calibration (`app.evaluation.precision`), with embeddings cached once per run. Nothing in `src/app` names the job use case.

**Tech Stack:** Python 3.12, `uv`, FastAPI, scikit-learn, sentence-transformers, pytest.

**Spec:** `docs/superpowers/specs/2026-12-04-document-trainer-design.md` (Delivery step 1). Steps 2 (spans, list slots) and 3 (normalizers) get their own plans once this ships.

## Global Constraints

- No job name, field name or value in `src/app` (memory: engine agnostic to use cases). Tests may use `uses_cases/job_description` as a real fixture, and small synthetic use cases otherwise.
- Message use cases: requests, responses, artifacts and reports unchanged. Every existing test still passes.
- Every learned decision abstains below the precision target; default `precision_target: 0.90`.
- Encoders load from local folders only, never the network at training or inference time.
- No fixed training-time budget; record each part's wall-clock seconds in `metrics.json`.
- Do not commit artifacts, models, encoders or caches.
- Run tests with `uv run pytest`; lint with `uv run ruff check .` and `uv run mypy src` (as in AGENTS.md).

## Review Focus

1. A label value with fewer than 2 training examples (e.g. `role_kind: ai_training` = 2, `engagement: per_task` = 4): CV must not crash; the class may be unreachable, the label still trains. → test in Task 2.
2. A label whose CV precision never reaches the target: threshold `None`, the model always abstains, `/v1/parse` returns the `unstated` value (or no label) instead of a guess. → tests in Tasks 2 and 4.
3. A version trained for `en` only, asked to parse French text: empty response like the message engine, not a 500. → test in Task 4.
4. Studio's Models page opening a document version's `evaluation.json`: the report keeps `languages.<lang>.labels.<name>` with numeric fields so `LabelMetrics` renders it, and `intent` may be absent. → test in Task 5.
5. Restart with a trained document version on disk: `servable_languages` must recognise it (it currently requires `intent.joblib` and a slot model), or the store will refuse to serve it. → test in Task 3.

---

### Task 1: Encoder per language

**Files:**
- Modify: `src/settings/envs.py` (add `encoders`), `src/app/classification/encoder.py` (`download` takes a model id; `SentenceEncoder` input prefix)
- Test: `tests/unit/classification/test_encoder.py`, `tests/unit/test_settings.py`

**Interfaces:**
- Produces: `Settings.encoders: dict[str, Path] = {"en": Path("models/encoders/bge-small-en-v1.5"), "fr": Path("models/encoders/multilingual-e5-small")}`
- Produces: `encoder_for(settings: Settings, language: LanguageCode) -> SentenceEncoder` in `app/classification/encoder.py` (raises `FileNotFoundError` with the download command when missing).
- Produces: CLI `uv run python -m app.classification.encoder download --model-id intfloat/multilingual-e5-small --to models/encoders/multilingual-e5-small`; default model id unchanged.
- `SentenceEncoder` reads an optional `PREFIX` file in the model folder and prepends it to every text (e5 needs `"query: "`); `download` writes `PREFIX` containing `query: ` when the model id starts with `intfloat/multilingual-e5`.

- [ ] **Step 1: Failing tests** — `test_settings_default_encoders` asserts the two default paths; `test_encoder_for_missing_folder` asserts `FileNotFoundError` whose message contains `download --model-id`; `test_sentence_encoder_prefix` (monkeypatch `sentence_transformers.SentenceTransformer` with a stub recording inputs) asserts `encode(["x"])` passes `["query: x"]` when `PREFIX` exists.
- [ ] **Step 2: Run** `uv run pytest tests/unit/classification/test_encoder.py tests/unit/test_settings.py -v` — expect FAIL.
- [ ] **Step 3: Implement** the settings field, `encoder_for`, the prefix, and `--model-id`.
- [ ] **Step 4: Run** the same command — expect PASS.
- [ ] **Step 5: Download** `uv run python -m app.classification.encoder download --model-id intfloat/multilingual-e5-small --to models/encoders/multilingual-e5-small` (not committed; `models/` is in `.gitignore`).
- [ ] **Step 6: Commit** `feat(encoder): one encoder per language, multilingual-e5 for fr`

### Task 2: Document label trainer

**Files:**
- Modify: `src/app/core/contracts/use_case.py` (add `UseCase.precision_target: float = Field(default=0.90, gt=0, le=1)`)
- Create: `src/app/documents/labels.py` (model), `src/app/documents/training.py` (CLI + `train_language`)
- Test: `tests/unit/documents/test_labels.py`, `tests/unit/documents/test_training.py`, `tests/unit/core/test_use_case_schema.py`

**Interfaces:**
- Consumes: `EncoderClassifier`, `CachedEncoder`, `Encoder` (encoder.py); `cv_threshold` (precision.py); `KeywordRules` (rules.py); `DocDataset`, `DocLabel`, `load_document_dataset` (documents/dataset.py).
- Produces in `labels.py`:
  - `label_input_text(example: DocExample, label_input: LabelInput) -> str` — the `fields` joined by `"\n"` (`text` → `example.text`, other names → the example's field, skipped when `None`). `segments` is ignored in this step.
  - `label_sets(ds: DocDataset, use_case: UseCase) -> dict[str, tuple[list[str], list[str]]]` — per label in `use_case.labels`: (input texts, gold values) from the `DocLabel` items whose `type` is the label name and the example's intent is in `applies_to` (empty = every intent but `none`).
  - `class DocumentLabelModel` with fields `name: str`, `classifier: EncoderClassifier | None`, `threshold: float | None`, `rules: KeywordRules | None`, `unstated: str | None`; `predict(text: str) -> tuple[str, float | None, Literal["rules", "classifier", "default"]] | None` — rules first (confidence `None`), then the classifier at or above `threshold`, else `(unstated, None, "default")` when `unstated` is set, else `None`; `save(path: Path)` / `load(path: Path, encoder: Encoder) -> DocumentLabelModel` (joblib dict + `EncoderClassifier.save` alongside).
- Produces in `training.py`:
  - `train_language(train: DocDataset, eval_: DocDataset, use_case: UseCase, use_case_dir: Path, encoder: Encoder, out: Path) -> dict[str, Any]` — writes `out/labels/<name>.joblib` per label and returns metrics.
  - `main(argv: Sequence[str] | None = None) -> int` — same arguments as `app.classification.training.main` (`--use-case --root --language --version --out`) plus `--encoders` (JSON `{"en": "...", "fr": "..."}`; default `Settings().encoders`). Writes `<out>/<uc>/<version>/classifiers/<lang>/` through a staging folder like the message trainer.
- Artifact layout: `classifiers/<lang>/labels/<label>.joblib`, `classifiers/<lang>/metrics.json`.
- Metrics per label: `train_examples`, `eval_examples`, `threshold`, `precision` (eval, on emitted classifier predictions), `coverage` (share emitted by rules or classifier), `macro_f1` (eval, abstentions count as the `unstated` value), `support` (eval per class), `rules` (the `KeywordRules.fit` report, if any), `seconds`. Top level: `intent` = `{"fixed": "<name>"}` when one intent has training examples (no intent classifier), `dataset_versions`, `use_case`, `model_version`, `encoder` (its `name`).
- When two or more intents have training examples, train an `intent` `DocumentLabelModel` on `example.text` with `unstated=None` and save it as `classifiers/<lang>/intent.joblib`.

Calibration call: `cv_threshold(texts, values, use_case.precision_target, factory=lambda: EncoderClassifier(cached))` where `cached = CachedEncoder(encoder)` is built once per language, so each text is embedded once across all labels and folds. Labels with fewer than 2 distinct training values are skipped with `{"skipped": "fewer than 2 classes"}`.

- [ ] **Step 1: Failing tests** (all with `FakeEncoder` from `tests/unit/classification/fake_encoder.py` and a synthetic 2-label document use case built in a `tmp_path` fixture, ~40 examples):
  - `test_use_case_precision_target_default` → `UseCase(...).precision_target == 0.90`; `0` and `1.5` rejected.
  - `test_label_sets_reads_doc_labels_and_applies_to` → a label with `applies_to: [other.intent]` gets no rows from `x.intent` examples.
  - `test_predict_abstains_to_unstated` → `threshold=None` model returns `("unstated", None, "default")`; with `unstated=None` returns `None`.
  - `test_predict_rules_win` → a rule matching the text returns its value with source `"rules"` even when the classifier disagrees.
  - `test_save_load_roundtrip` → same `predict` output after `load`.
  - `test_train_language_writes_labels_and_metrics` → files `labels/<name>.joblib` exist; metrics keys exactly as listed above; `metrics["intent"] == {"fixed": "x.intent"}`.
  - `test_rare_class_does_not_crash` → a value with 1 training example trains, metrics present.
  - `test_unreachable_target_abstains` → random labels give `threshold is None`, `coverage == 0.0`.
  - `test_encoder_embeds_each_text_once` → `FakeEncoder.calls` equals the number of distinct encode batches, and no text is passed to the fake twice (wrap the fake to record texts).
- [ ] **Step 2: Run** `uv run pytest tests/unit/documents tests/unit/core/test_use_case_schema.py -v` — expect FAIL.
- [ ] **Step 3: Implement** `precision_target`, `labels.py`, `training.py`.
- [ ] **Step 4: Run** the same command — expect PASS.
- [ ] **Step 5: Commit** `feat(documents): calibrated document-label trainer`

### Task 3: Training through the API

**Files:**
- Modify: `src/app/training/service.py` (remove the guard at lines 130–135; branch in `execute_training`), `src/app/artifacts.py` (`servable_languages`), `src/app/api/training.py:91` (`trainable_languages`)
- Test: `tests/unit/api/test_training_endpoint.py`, `tests/unit/training/` (existing service tests), `tests/unit/test_artifacts.py` or wherever `servable_languages` is tested (grep)

**Interfaces:**
- Consumes: `app.documents.training.main`.
- Produces: `execute_training` for a document use case runs `train_documents([*common, "--encoders", json.dumps({k: str(v) for k, v in settings.encoders.items()})])`, skips slot training, and adds `"kind": "document"` to `training.json` (message manifests unchanged: no `kind` key).
- Produces: `servable_languages(version_dir, languages)` — when the manifest has `kind == "document"`, a language is servable if `classifiers/<lang>/labels/` is a directory; otherwise the current rule.
- `trainable_languages` for document use cases: same rule as message use cases (both splits present).

- [ ] **Step 1: Failing tests** — replace `test_document_use_case_not_trainable` with `test_document_use_case_trains` (POST returns 202, job record `succeeded` with the fake trainer) and `test_document_use_case_listed_untrainable` with `test_document_use_case_listed_trainable` (`trainable_languages == ["en", "fr"]`); add `test_execute_training_document_branch` (monkeypatch `train_documents` and `train_slots`; assert documents called with `--encoders`, slots not called, manifest `kind == "document"`); add `test_servable_languages_document` (manifest with `kind: document` and `classifiers/en/labels/` → `["en"]`; message rule unchanged).
- [ ] **Step 2: Run** `uv run pytest tests/unit/api/test_training_endpoint.py tests/unit/training -v` — expect FAIL.
- [ ] **Step 3: Implement** the branch, manifest key, `servable_languages`, `trainable_languages`.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q` — expect PASS (whole unit suite: message paths unchanged).
- [ ] **Step 5: Commit** `feat(training): train document use cases through POST /v1/training`

### Task 4: Serving labels

**Files:**
- Create: `src/app/inference/document.py`
- Modify: `src/app/inference/store.py` (`load`, ~line 243), `src/app/core/contracts/inference.py` (`InferenceRequest.fields`)
- Test: `tests/unit/inference/test_document_engine.py`, `tests/unit/core/test_contracts.py`

**Interfaces:**
- Consumes: `DocumentLabelModel.load`, `encoder_for`, `label_input_text` (with a `DocExample`-like input: build one from the request: `id="request"`, `text`, `intent`, and `fields`).
- Produces: `InferenceRequest.fields: dict[str, str] = {}` (optional; message engine ignores it).
- Produces: `class DocumentEngine` with `version`, `use_case`, `parse(request: InferenceRequest, *, detector: LanguageDetector | None = None) -> InferenceResponse`, and `from_artifacts(use_case: UseCase, artifacts_dir: Path, *, version: str, languages: list[LanguageCode], encoders: dict[str, Path], detector: LanguageDetector | None = None) -> DocumentEngine`.
- `parse` behavior:
  - Language: same rule as `InferenceEngine.parse` (request language, else detector; unknown or untrained language → the same empty response shape).
  - A `fields` key not in `use_case.input_fields` → `ValueError("unknown input field: <name>")`, which the API maps to 422 (check how `/v1/parse` maps errors; add the mapping if absent).
  - Intent: fixed intent (from `metrics.json["intent"]["fixed"]`) with confidence `1.0`, or the `intent.joblib` model's prediction; abstention → `intent=None`, no labels.
  - Labels: for each label applying to the intent, `predict(label_input_text(...))`; a result adds `MessageLabel(name, value)`.
  - Slots (when `options.include_slots`): every slot of the intent. A slot with `accepted_labels` and a label result → `SlotValue(value=value, type="label", required=slot.required, status=FILLED, source="label" or "default" when the source was `"default"`, confidence=conf)`; a label slot with no result → `status=EMPTY, reason="below the precision threshold"`; an entity slot → `status=EMPTY, reason="entity extraction is not trained for document use cases yet"`. `missing_slots` lists required slots that are not filled.
  - `entities=[]`; `metadata` as in the message engine.
- Store: `load(ref)` returns `DocumentEngine.from_artifacts(...)` when `ref.use_case.is_document` (artifacts source only; packaging of document versions is out of scope — `ref.source == "package"` for a document use case raises `ModelUnavailableError("document use cases are served from artifacts only")`).

- [ ] **Step 1: Failing tests** — train a tiny version with `train_language` + `FakeEncoder` in a fixture (monkeypatch `encoder_for` to return the fake), then:
  - `test_parse_returns_labels_and_label_slots` → labels present, label slots `filled` with `source="label"`.
  - `test_abstained_label_uses_unstated_default` → slot `source == "default"`, value `"unstated"`.
  - `test_abstained_label_without_unstated_is_empty` → slot `status == "empty"`, label absent.
  - `test_entity_slots_empty_with_reason`.
  - `test_untrained_language_returns_empty_response` (trained `en`, request `language="fr"`).
  - `test_unknown_input_field_rejected` → `ValueError`; plus an API test that `/v1/parse` with `fields: {"nope": "x"}` returns 422.
  - `test_store_loads_document_engine` → `ModelStore` loader returns a `DocumentEngine` for a document `ModelRef`.
- [ ] **Step 2: Run** `uv run pytest tests/unit/inference tests/unit/core -v` — expect FAIL.
- [ ] **Step 3: Implement** `DocumentEngine`, `fields`, the store branch and error mapping.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q` — expect PASS.
- [ ] **Step 5: Commit** `feat(inference): serve document labels and label slots`

### Task 5: Document scorecard

**Files:**
- Create: `src/app/evaluation/documents.py`
- Modify: `src/app/training/jobs.py` (`evaluate_version`, line 168)
- Test: `tests/unit/evaluation/test_documents.py`, `tests/unit/training/` (evaluate_version branch)

**Interfaces:**
- Consumes: `DocumentEngine`, `label_sets`.
- Produces: `evaluate_documents(*, use_case: UseCase, engine: DocumentEngine, eval_paths: dict[LanguageCode, Path]) -> dict[str, Any]` returning `{"kind": "document", "languages": {lang: {"examples": n, "labels": {name: {"precision", "recall", "coverage", "macro_f1", "accuracy", "support"}}, "per_class": {name: {value: {"precision", "recall", "support"}}}}}}`. Label `precision` counts only emitted (non-default) values; `accuracy`/`macro_f1` treat defaults as predictions of the `unstated` value; `recall` is correct emitted / gold non-unstated.
- `evaluate_version`: for a document use case, build the engine with `DocumentEngine.from_artifacts` and call `evaluate_documents`; no Duckling client.

- [ ] **Step 1: Failing tests** — `test_scorecard_shape` (keys above, numbers in `[0, 1]`); `test_precision_ignores_defaults` (an engine stub that always abstains → `precision` is `None`, `coverage == 0`); `test_studio_compatible_shape` (every `languages.<lang>.labels.<name>` is a mapping with at least one numeric field, no `intent` key required); `test_evaluate_version_document_branch` (monkeypatched engine; message branch untouched).
- [ ] **Step 2: Run** `uv run pytest tests/unit/evaluation tests/unit/training -v` — expect FAIL.
- [ ] **Step 3: Implement** `evaluate_documents` and the branch.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q`, then `cd ui && npm run build` (types unchanged; must still compile) — expect PASS.
- [ ] **Step 5: Commit** `feat(evaluation): document label scorecard`

### Task 6: Real run and docs

**Files:**
- Modify: `README.md` (training errors line ~278; use case table ~369), `ARCHITECTURE.md` (document use cases section ~165, table ~191), `ROADMAP.md` (Phase 10 guard line; "Next" item → step 1 done, steps 2–3 next)
- Test: none new; this task verifies on real data.

- [ ] **Step 1: Real training** — start the API (`uv run start`), `POST /v1/training {"use_case": "job_description"}`, poll `status_url` until `succeeded` and evaluation `succeeded`. Record per-label `seconds`, `threshold`, `coverage`, `precision` from `classifiers/en/metrics.json` and the eval scorecard.
- [ ] **Step 2: Parse check** — `POST /v1/parse` with one eval posting (`use_case: job_description`, `reference_time`, `timezone: Africa/Casablanca`); confirm 7 labels/label slots and entity slots `empty` with the reason.
- [ ] **Step 3: Docs** — README: document use cases are trainable (labels now; spans and normalized entities in later steps), the encoder download commands for both languages; ARCHITECTURE: the document training/inference/evaluation branch and artifact layout; ROADMAP: mark step 1 done with the measured numbers from Step 1.
- [ ] **Step 4: Full check** — `uv run pytest -q`, `uv run ruff check .`, `uv run mypy src` — all pass.
- [ ] **Step 5: Commit** `docs: document use cases train document labels through the API`
