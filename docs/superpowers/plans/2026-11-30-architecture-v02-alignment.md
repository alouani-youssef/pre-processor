# Phase 1.5: Architecture v0.2 Alignment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the ontology schema, the slot contracts and `use_cases/reservation_management.yaml` match ARCHITECTURE.md / TECHNICAL_SPECS v0.2, and make `main`'s ontology load again.

**Architecture:**

- Per-type constraint models live in a new `app.core.contracts.constraints` module.
- `EntityDefinition` parses its `constraints` with the model for its `type`.
- `UseCase` checks each slot's constraints against every entity the slot accepts, and rejects any that loosen the entity's bounds.
- The YAML is rewritten to the strict format. Nothing is evaluated at runtime yet.

**Tech Stack:** Python 3.12, Pydantic v2, PyYAML, pytest, ruff, mypy (strict, pydantic plugin). Run everything with `uv run`.

**Spec:** `docs/superpowers/specs/2026-11-30-architecture-v02-alignment-design.md` (architecture: `ARCHITECTURE.md` §4, `TECHNICAL_SPECS.md` §4.6, §6.5)

## Global Constraints

- Supported languages stay `"en"`, `"fr"` (`LanguageCode`). Do not add `ar`.
- Do not edit anything under `use_cases/reservation/en|fr|ar/` (owner-maintained datasets).
- All contract models extend `FrozenModel` (`frozen=True, extra="forbid"`): unknown keys must fail.
- No FastAPI or SQLAlchemy imports in `app.core`.
- No constraint _evaluation_ (date math, phone parsing, regex matching of values) in this phase. Only declaration and validation.
- Thresholds default to `language: 0.80`, `intent: 0.50`, `slot: 0.50`.
- Work on branch `phase-1.5-v02-alignment`. Commit messages carry no Co-authored-by trailers and no mention of Claude.
- Verification gate for every task: `uv run pytest -q`, `uv run ruff check . && uv run ruff format --check .`, and `uv run mypy src tests` must all pass. Task 4 is the exception: the 3 loader tests fail until Task 4 lands.

## Review Focus

1. **A typo in a constraint key** (`maxx: 20`): loading must fail, and the message must name the key and the type, never ignore it. → Task 1 `test_unknown_key_is_rejected`, Task 2 `test_entity_constraint_typo_is_rejected`.
2. **A role slot that accepts entities of mixed types** with a constraint that only one of those types allows (e.g. `max` on `previous_value`, which also accepts `booking_date`): rejected, naming the entity. → Task 2 `test_slot_constraint_must_fit_every_accepted_entity`.
3. **A slot that sets a bound the entity leaves open** (the entity has no `max`, the slot sets `max: 20`): allowed, since there's nothing to loosen. → Task 1 `test_bound_absent_on_entity_is_not_loosening`.
4. **A `none` intent declared by habit in a new use case**: rejected with a message saying it is built in. → Task 2 `test_declaring_none_is_rejected`.
5. **A broken regex in `reference.pattern`**: must fail at load time, not crash the extractor in Phase 3. → Task 1 `test_reference_pattern_must_compile`.
6. **A status alias with a typo'd canonical value** (`"confirmd"`) or an alias block for an unsupported language (`ar`): load error. → Task 2 `test_alias_target_must_be_allowed`, `test_alias_language_must_be_supported`.

---

### Task 1: Per-type constraint models

**Files:**

- Create: `src/app/core/contracts/constraints.py`
- Modify: `src/app/core/contracts/__init__.py` (exports)
- Test: `tests/unit/core/test_constraints.py`

**Interfaces:**

- Produces:
  - one model per type, all `FrozenModel` with every field optional (default `None`):
    - `NumberConstraints(min: float | None, max: float | None, integer: bool | None)`
    - `DateConstraints(not_before: date | Literal["reference_date"] | None, not_after: same, max_days_ahead: int | None (ge=0))`
    - `TimeConstraints(between: tuple[str, str] | None (each HH:MM, 24h), step_minutes: int | None (ge=1, le=60))`
    - `PhoneConstraints(default_region: str | None, allowed_regions: list[str] | None)`. Regions match `^[A-Z]{2}$`.
    - `EmailConstraints()` and `StatusConstraints()`, both with no fields
    - `ReferenceConstraints(pattern: str | None)`. The pattern must pass `re.compile`.
    - `RatingConstraints(scales: list[int] | None)`. Each scale is >= 2, and the list is non-empty when set.
    - `PersonConstraints(min_tokens: int | None, max_tokens: int | None, max_length: int | None)`, each >= 1
    - `TextConstraints(min_length: int | None, max_length: int | None)`, each >= 1
  - Every model with a lower/upper pair (`min`/`max`, `min_tokens`/`max_tokens`, `min_length`/`max_length`) rejects lower > upper. `DateConstraints` rejects `not_before > not_after` when both are literal dates.
  - `Constraints = NumberConstraints | DateConstraints | ... | TextConstraints` (type alias)
  - `CONSTRAINT_MODELS: dict[EntityType, type[Constraints]]`, keyed by all 10 types
  - `parse_constraints(entity_type: EntityType, raw: Mapping[str, Any]) -> Constraints`. Before validating, unknown keys raise `ValueError(f"unknown constraint key '{key}' for type '{entity_type}'")`, sorted, first one reported.
  - `loosened_keys(entity: Constraints, slot: Constraints) -> list[str]`: the keys where the slot loosens the entity. Lower bounds (`min`, `min_tokens`, `min_length`): slot < entity. Upper bounds (`max`, `max_tokens`, `max_length`, `max_days_ahead`): slot > entity. A key counts only when both sides set it.
  - `EntityType` moves into this module, now with `"rating"` added, and `use_case.py` imports it from here.

- [ ] **Step 1: Write the failing tests** in `tests/unit/core/test_constraints.py`:

```python
def test_parses_number_constraints() -> None:
    c = parse_constraints("number", {"min": 1, "max": 50, "integer": True})
    assert isinstance(c, NumberConstraints) and c.max == 50

def test_unknown_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown constraint key 'maxx' for type 'number'"):
        parse_constraints("number", {"maxx": 20})

def test_key_of_another_type_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown constraint key 'max' for type 'date'"):
        parse_constraints("date", {"max": 3})

def test_email_and_status_take_no_keys() -> None:
    assert parse_constraints("email", {}) == EmailConstraints()
    with pytest.raises(ValueError):
        parse_constraints("status", {"values": ["x"]})

def test_min_above_max_is_rejected() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("number", {"min": 10, "max": 2})

def test_date_accepts_reference_date_literal() -> None:
    c = parse_constraints("date", {"not_after": "reference_date", "not_before": "2026-01-01"})
    assert c.not_after == "reference_date" and c.not_before == date(2026, 1, 1)

def test_time_between_must_be_hh_mm() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("time", {"between": ["7pm", "23:00"]})

def test_phone_region_must_be_iso_alpha2() -> None:
    assert parse_constraints("phone", {"default_region": "MA"}).default_region == "MA"
    with pytest.raises(ValidationError):
        parse_constraints("phone", {"default_region": "morocco"})

def test_reference_pattern_must_compile() -> None:
    with pytest.raises(ValidationError):
        parse_constraints("reference", {"pattern": "^[A-Z"})

def test_rating_scales() -> None:
    assert parse_constraints("rating", {"scales": [5, 10]}).scales == [5, 10]
    with pytest.raises(ValidationError):
        parse_constraints("rating", {"scales": [1]})

def test_every_type_has_a_model() -> None:
    assert set(CONSTRAINT_MODELS) == set(get_args(EntityType))
    assert "rating" in get_args(EntityType)

def test_loosening_upper_and_lower_bounds() -> None:
    entity = NumberConstraints(min=1, max=50)
    assert loosened_keys(entity, NumberConstraints(max=20)) == []
    assert loosened_keys(entity, NumberConstraints(min=0, max=60)) == ["max", "min"]

def test_bound_absent_on_entity_is_not_loosening() -> None:
    assert loosened_keys(NumberConstraints(), NumberConstraints(max=20)) == []
```

`loosened_keys` returns its keys sorted.

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/unit/core/test_constraints.py -q`
Expected: collection error, `ModuleNotFoundError` / `ImportError` for `app.core.contracts.constraints`.

- [ ] **Step 3: Implement `constraints.py`** with the interfaces above. Move `EntityType` there, add `"rating"`, and re-export from `use_case.py` and `__init__.py` (add `Constraints`, `CONSTRAINT_MODELS`, `parse_constraints`, `loosened_keys` and the ten model names to `__all__`).

- [ ] **Step 4: Run the tests and the gate**

Run: `uv run pytest tests/unit/core -q && uv run ruff check . && uv run mypy src tests`
Expected: all of `tests/unit/core` passes, with no lint or type errors.

- [ ] **Step 5: Commit**

```bash
git add src/app/core/contracts/constraints.py src/app/core/contracts/__init__.py src/app/core/contracts/use_case.py tests/unit/core/test_constraints.py
git commit -m "feat(contracts): add per-type constraint models and loosening check"
```

---

### Task 2: Ontology schema v0.2

**Files:**

- Modify: `src/app/core/contracts/use_case.py`
- Modify: `src/app/core/contracts/__init__.py` (export `Thresholds`)
- Test: `tests/unit/core/test_use_case_schema.py`

**Interfaces:**

- Consumes: `parse_constraints`, `loosened_keys`, `Constraints`, `EntityType` from Task 1.
- Produces:
  - `IntentDefinition.name` pattern becomes `^([a-z_]+\.[a-z_]+|none)$`, plus a constant `NONE_INTENT = "none"`.
  - A `mode="before"` validator on `UseCase` rejects a declared `none`, then appends `{"name": "none", "description": "Out-of-scope message (built in)"}` to the raw `intents`. So `UseCase.intents` always ends with `none`.
  - `EntityDefinition` gains:
    - `description: str | None = None`
    - `constraints: Constraints | None = None`. A raw mapping is parsed with `parse_constraints(type, raw)` in a `mode="before"` validator.
    - `aliases: dict[LanguageCode, dict[str, str]] | None = None`
  - `LabelDefinition` gains `description: str | None = None`.
  - `SlotDefinition` gains `constraints: dict[str, Any] = {}`. It stays raw, because a slot can accept entities of several types.
  - `SlotDefinition` gains `accepted_labels: list[str] = []`, and `accepted_entities` defaults to `[]`. A slot must accept at least one entity or label.
  - `Thresholds(FrozenModel)`: `language: float = 0.80`, `intent: float = 0.50`, `slot: float = 0.50`, each `Field(ge=0, le=1)`
  - `UseCase` gains `thresholds: Thresholds = Field(default_factory=Thresholds)`.
- New `UseCase` / `EntityDefinition` rules, with these exact messages:
  - `aliases` on a non-`status` entity → `entities.<name>: aliases are only allowed on status entities`
  - a `status` entity without `allowed_values` → `entities.<name>: status entities need allowed_values`
  - an alias target outside `allowed_values` → `entities.<name>.aliases.<lang>: '<alias>' maps to unknown value '<target>'`
  - `none` declared in `intents` → `intents: 'none' is built in, do not declare it`
  - a slot with neither entities nor labels → `slots.<intent>.<slot>: accepts no entity or label`
  - an unknown label in `accepted_labels` → `slots.<intent>.<slot>: unknown label '<label>'`
  - slots defined for `none` → `slots.none: the none intent takes no slots`
  - for each slot and each accepted entity, `parse_constraints(entity.type, slot.constraints)` fails → `slots.<intent>.<slot>: <error> (entity '<entity>')`
  - `loosened_keys(entity.constraints or CONSTRAINT_MODELS[entity.type](), parsed)` is non-empty → `slots.<intent>.<slot>: constraint '<key>' loosens entity '<entity>'`

- [ ] **Step 1: Write the failing tests.** `MINIMAL` is unchanged. Add:

```python
def test_none_intent_is_built_in() -> None:
    names = [i.name for i in UseCase.model_validate(MINIMAL).intents]
    assert names == ["reservation.create", "none"]

def test_declaring_none_is_rejected() -> None:
    data = variant(); data["intents"].append({"name": "none"})
    with pytest.raises(ValidationError, match="'none' is built in"):
        UseCase.model_validate(data)

def test_slot_accepts_labels() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {"name": "topic", "accepted_labels": ["policy_topic"]})
    slot = UseCase.model_validate(data).slots_for("reservation.create")[1]
    assert slot.accepted_labels == ["policy_topic"] and slot.accepted_entities == []

def test_slot_unknown_label_is_rejected() -> None:
    data = variant()
    data["slots"]["reservation.create"][0]["accepted_labels"] = ["nope"]
    with pytest.raises(ValidationError, match="unknown label 'nope'"):
        UseCase.model_validate(data)

def test_slot_needs_entity_or_label() -> None:
    data = variant()
    data["slots"]["reservation.create"].append({"name": "x"})
    with pytest.raises(ValidationError, match="accepts no entity or label"):
        UseCase.model_validate(data)

def test_none_intent_takes_no_slots() -> None:
    data = variant(); data["slots"]["none"] = []
    with pytest.raises(ValidationError, match="slots.none: the none intent takes no slots"):
        UseCase.model_validate(data)

def test_thresholds_default_and_bounds() -> None:
    t = UseCase.model_validate(MINIMAL).thresholds
    assert (t.language, t.intent, t.slot) == (0.80, 0.50, 0.50)
    data = variant(); data["thresholds"] = {"slot": 1.5}
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)

def test_entity_constraints_are_typed() -> None:
    data = variant(); data["entities"][0]["constraints"] = {"min": 1, "max": 50, "integer": True}
    c = UseCase.model_validate(data).entities[0].constraints
    assert isinstance(c, NumberConstraints) and c.max == 50

def test_entity_constraint_typo_is_rejected() -> None:
    data = variant(); data["entities"][0]["constraints"] = {"maxx": 50}
    with pytest.raises(ValidationError, match="unknown constraint key 'maxx' for type 'number'"):
        UseCase.model_validate(data)

def test_slot_constraint_may_tighten() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"min": 1, "max": 50}
    data["slots"]["reservation.create"][0]["constraints"] = {"max": 20}
    UseCase.model_validate(data)

def test_slot_constraint_may_not_loosen() -> None:
    data = variant()
    data["entities"][0]["constraints"] = {"min": 1, "max": 50}
    data["slots"]["reservation.create"][0]["constraints"] = {"max": 80}
    with pytest.raises(ValidationError, match="constraint 'max' loosens entity 'party_size'"):
        UseCase.model_validate(data)

def test_slot_constraint_must_fit_every_accepted_entity() -> None:
    data = variant()
    data["slots"]["reservation.create"].append(
        {"name": "new_value", "accepted_entities": ["party_size", "booking_date"],
         "accepts_roles": ["new"], "constraints": {"max": 20}})
    with pytest.raises(ValidationError, match=r"slots\.reservation\.create\.new_value: .*'max'.*entity 'booking_date'"):
        UseCase.model_validate(data)

def test_rating_type_is_accepted() -> None:
    data = variant()
    data["entities"].append({"name": "feedback_rating", "type": "rating", "constraints": {"scales": [5, 10]}})
    UseCase.model_validate(data)

def test_status_aliases() -> None:
    data = variant()
    data["entities"].append({"name": "reservation_status", "type": "status",
        "allowed_values": ["confirmed", "pending"],
        "aliases": {"en": {"approved": "confirmed"}, "fr": {"en attente": "pending"}}})
    UseCase.model_validate(data)

def test_alias_target_must_be_allowed() -> None:
    data = variant()
    data["entities"].append({"name": "reservation_status", "type": "status",
        "allowed_values": ["confirmed"], "aliases": {"en": {"approved": "confirmd"}}})
    with pytest.raises(ValidationError, match="'approved' maps to unknown value 'confirmd'"):
        UseCase.model_validate(data)

def test_alias_language_must_be_supported() -> None:
    data = variant()
    data["entities"].append({"name": "reservation_status", "type": "status",
        "allowed_values": ["confirmed"], "aliases": {"ar": {"مؤكد": "confirmed"}}})
    with pytest.raises(ValidationError):
        UseCase.model_validate(data)

def test_aliases_only_on_status() -> None:
    data = variant(); data["entities"][1]["aliases"] = {"en": {"tmrw": "tomorrow"}}
    with pytest.raises(ValidationError, match="aliases are only allowed on status entities"):
        UseCase.model_validate(data)

def test_status_needs_allowed_values() -> None:
    data = variant(); data["entities"].append({"name": "s", "type": "status"})
    with pytest.raises(ValidationError, match="status entities need allowed_values"):
        UseCase.model_validate(data)

def test_description_on_entities_and_labels() -> None:
    data = variant()
    data["entities"][0]["description"] = "Guests"
    data["labels"][0]["description"] = "Topic"
    UseCase.model_validate(data)
```

(Format these with ruff; the semicolons above are for brevity.)

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/unit/core/test_use_case_schema.py -q`
Expected: the new tests FAIL (for example, no built-in `none`, `thresholds` / `constraints` / `aliases` reported as extra inputs).

- [ ] **Step 3: Implement the schema changes and rules** in `use_case.py`, using the interfaces and messages above. Put the slot-constraint checks in the existing `_check_references` validator, after the unknown-entity check, so that unknown entities are still reported first.

- [ ] **Step 4: Run the gate**

Run: `uv run pytest tests/unit/core -q && uv run ruff check . && uv run mypy src tests`
Expected: `tests/unit/core` passes. The 3 tests in `tests/unit/use_cases/test_loader.py` still fail, which is expected until Task 4.

- [ ] **Step 5: Commit**

```bash
git add src/app/core/contracts/use_case.py src/app/core/contracts/__init__.py tests/unit/core/test_use_case_schema.py
git commit -m "feat(ontology): typed constraints, rating type, built-in none intent, label slots, thresholds and status aliases"
```

---

### Task 3: Slot diagnostics and open-bound numbers

**Files:**

- Modify: `src/app/core/contracts/slots.py`
- Create: `src/app/core/contracts/values.py`
- Modify: `src/app/core/contracts/__init__.py`
- Test: `tests/unit/core/test_contracts.py`

**Interfaces:**

- Produces:
  - `RejectedCandidate(FrozenModel)` with:
    - `value: Any`
    - `start: int` (ge=0) and `end: int` (> start)
    - `confidence: float | None` (ge=0, le=1)
    - `reason: str`
  - `SlotValue` gains:
    - `confidence: float | None = None` (ge=0, le=1)
    - `reason: str | None = None`
    - `rejected: list[RejectedCandidate] = []`
  - Rule: `status != FILLED` requires a `reason`, with the message `slot status '<status>' needs a reason`.
  - `values.py`: `OpenBound(FrozenModel)` with `min: int` (ge=0), plus `NumberValue = int | OpenBound`. Docstring: `">6" → OpenBound(min=7)`, `">=10" → OpenBound(min=10)`.

- [ ] **Step 1: Write the failing tests** in `tests/unit/core/test_contracts.py`:

```python
def test_slot_value_carries_diagnostics() -> None:
    slot = SlotValue(value=None, type="number", required=True, status=SlotStatus.INVALID,
        confidence=0.4, reason="every candidate breaks an entity constraint",
        rejected=[RejectedCandidate(value=80, start=17, end=19, confidence=0.9, reason="max 50")])
    dumped = slot.model_dump(mode="json")
    assert dumped["rejected"][0]["reason"] == "max 50" and dumped["confidence"] == 0.4

def test_non_filled_slot_needs_reason() -> None:
    with pytest.raises(ValidationError, match="slot status 'missing' needs a reason"):
        SlotValue(type="number", required=True, status=SlotStatus.MISSING)

def test_filled_slot_defaults() -> None:
    slot = SlotValue(value=3, type="number", required=True, status=SlotStatus.FILLED)
    assert (slot.confidence, slot.reason, slot.rejected) == (None, None, [])

def test_rejected_candidate_span() -> None:
    with pytest.raises(ValidationError):
        RejectedCandidate(value=1, start=5, end=5, confidence=None, reason="x")

def test_slot_confidence_bounds() -> None:
    with pytest.raises(ValidationError):
        SlotValue(value=3, type="number", required=True, status=SlotStatus.FILLED, confidence=1.2)

def test_open_bound_number() -> None:
    assert OpenBound(min=7).model_dump() == {"min": 7}
    with pytest.raises(ValidationError):
        OpenBound(min=-1)
```

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/unit/core/test_contracts.py -q`
Expected: `ImportError` for `RejectedCandidate` / `OpenBound`.

- [ ] **Step 3: Implement** the models above, and export `RejectedCandidate`, `OpenBound` and `NumberValue`.

- [ ] **Step 4: Run the gate**

Run: `uv run pytest tests/unit/core -q && uv run ruff check . && uv run mypy src tests`
Expected: pass. The existing response round-trip test still passes, because a FILLED slot needs no reason.

- [ ] **Step 5: Commit**

```bash
git add src/app/core/contracts/slots.py src/app/core/contracts/values.py src/app/core/contracts/__init__.py tests/unit/core/test_contracts.py
git commit -m "feat(contracts): slot confidence, reason and rejected candidates; open-bound numbers"
```

---

### Task 4: Rewrite the ontology YAML and update the roadmap

**Files:**

- Modify: `use_cases/reservation_management.yaml`
- Modify: `tests/unit/use_cases/test_loader.py`
- Modify: `ROADMAP.md`

**Interfaces:**

- Consumes: the schema from Tasks 1 and 2.

**The target YAML shape** (values from the spec):

- `version: 3`, `languages: [en, fr]`
- `thresholds: {language: 0.80, intent: 0.50, slot: 0.50}`
- **intents:** the 10 current ones with their descriptions; `none` is **removed** (built in)
- **entities:** each keeps only `name`, `type`, `description`, `extractor_hint` (where present now), plus the following:

| entity                        | change                                                                                                                                                        |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `party_size`                  | `constraints: {min: 1, max: 50, integer: true}`                                                                                                               |
| `phone`                       | `constraints: {default_region: MA}`                                                                                                                           |
| `booking_reference`           | `constraints: {pattern: '^[A-Za-z0-9-]+$'}`                                                                                                                   |
| `feedback_rating`             | **removed** as an entity (becomes a label, below)                                                                                                             |
| `stated_rating`               | **new**: `type: rating`, `extractor_hint: pattern`, `constraints: {scales: [5, 10]}`, description "Explicit rating written by the customer, e.g. 4/5, 10/10." |
| `reservation_status`          | `allowed_values` as now; `aliases: {en: …, fr: …}` copied from the current `normalization.aliases` (drop `ar`)                                                |
| `previous_value`, `new_value` | **removed** (they stay as slots)                                                                                                                              |

- All `validation`, `normalization`, `value_type` and `normalized_type` keys are removed.
- **labels:** `name`, `description`, `allowed_values` only. Add label `feedback_rating` with `allowed_values: ['1', '2', '3', '4', '5']`, description "Rating 1–5, predicted from the whole message." Keep the anchor on `modification_field.allowed_values`, because the role slots reference it.
- **slots:** as now; `feedback.submit.feedback_rating` becomes `accepted_entities: [stated_rating]`, `accepted_labels: [feedback_rating]`; plus `reservation.create.party_size.constraints: {max: 20}` and `feedback.submit.booking_date.constraints: {not_after: reference_date}`.

- [ ] **Step 1: Update the loader tests**

```python
def test_loads_reservation_ontology() -> None:
    uc = load_use_case(ONTOLOGY)
    assert uc.name == "reservation_management" and uc.languages == ["en", "fr"]
    assert len(uc.intents) == 11 and uc.intents[-1].name == "none"
    required = {s.name for s in uc.slots_for("reservation.create") if s.required}
    assert required == {"party_size", "booking_date", "booking_time", "customer_name"}
    assert (uc.thresholds.language, uc.thresholds.intent, uc.thresholds.slot) == (0.80, 0.50, 0.50)

def test_ontology_v02_entity_rules() -> None:
    entities = {e.name: e for e in load_use_case(ONTOLOGY).entities}
    assert "previous_value" not in entities and "new_value" not in entities
    rating = entities["stated_rating"]
    assert rating.type == "rating" and rating.constraints == RatingConstraints(scales=[5, 10])
    uc = load_use_case(ONTOLOGY)
    assert "feedback_rating" not in entities
    assert {lb.name: lb for lb in uc.labels}["feedback_rating"].allowed_values == ["1", "2", "3", "4", "5"]
    slot = {s.name: s for s in uc.slots_for("feedback.submit")}["feedback_rating"]
    assert (slot.accepted_entities, slot.accepted_labels) == (["stated_rating"], ["feedback_rating"])
    assert entities["phone"].constraints == PhoneConstraints(default_region="MA")
    status = entities["reservation_status"]
    assert set(status.aliases or {}) == {"en", "fr"}
    assert status.aliases is not None and status.aliases["fr"]["en attente"] == "pending"
```

Keep `test_ontology_covers_dataset_intents_and_types` and `test_loader_reports_unknown_entity_with_path` unchanged. They must pass against the new file.

- [ ] **Step 2: Run them and check they fail**

Run: `uv run pytest tests/unit/use_cases -q`
Expected: FAIL. The current YAML has `ar`, extra keys and `typed_union`.

- [ ] **Step 3: Rewrite `use_cases/reservation_management.yaml`** to the target shape above.

- [ ] **Step 4: Update `ROADMAP.md`**
  - Phase 1.5 heading becomes `✅`, with `Design: docs/superpowers/specs/2026-11-30-architecture-v02-alignment-design.md`
  - Phase 2 becomes `🔜`
  - Add these bullets under **Data work**:
    - explicit rating spans renamed `stated_rating`, normalized as `{value, scale}` (now `feedback_rating` with a bare number)
    - a `feedback_rating` label (`1`–`5`) on every `feedback.submit` example
    - open-ended party sizes as `{min: N}` (now the strings `'>6'` / `'>=10'`)
    - fix phone spans `"7"` and `555-9021`, and give US numbers their `+1`
  - In **Open decisions** row 5, mark `default_region: MA` as decided, used only for numbers without a country code.

- [ ] **Step 5: Run the full gate**

Run: `uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy src tests`
Expected: all tests pass (0 failed) and the tools are clean.

- [ ] **Step 6: Commit**

```bash
git add use_cases/reservation_management.yaml tests/unit/use_cases/test_loader.py ROADMAP.md
git commit -m "feat(ontology): rewrite reservation_management to the v0.2 schema"
```
