# Phase 6b: Slot resolution and states — design

**Size:** small project. It builds on 6a (tagged spans), layer 2 (typed entities with `metadata.fits`) and the ontology.

## `resolve_slots(intent, spans, entities, use_case, ctx) -> ResolvedSlots`

`ResolvedSlots` holds `slots: dict[str, SlotValue]` (every slot the intent defines), `missing: list[str]` and `labels: list[MessageLabel]` (the derived `modification_field`).

### 1. Candidates

For each slot of the intent, the candidates are the tagged spans it accepts:
- a **role slot** (`previous_value` / `new_value`): spans labelled with its own name
- **any other slot:** spans labelled with one of its `accepted_entities`

### 2. Value of a candidate (spec §6.5.1)

- **`person` / `text`:** the exact span text.
- **Typed:** the value of the extractor entity of the right type that overlaps the span most.
  - For a role slot, the type comes from the overlapping entity: a Duckling interval end (`part: endpoint`) is preferred, then a point value.
- **No overlapping entity of a usable type:** the candidate is rejected with the reason `no <type> value in "<text>"`.

### 3. Checks per candidate

- **Entity constraints:** `metadata.fits[<entity name>]` from layer 2. Any violation rejects the candidate.
- **Slot constraints** (business rules, `SlotDefinition.constraints`), evaluated with the same checker. A violation does not reject: the state becomes `needs_confirmation`.
- **Confidence:** the span's score. Below `thresholds.slot` (0.50), the candidate is rejected (`below threshold`).

### 4. Selection and state (spec §6.5.2–3)

| Situation | value | status | reason |
|---|---|---|---|
| no candidate at all | null | `missing` (required) / `empty` | `not mentioned` |
| candidates exist, every one is below the threshold | null | `missing` / `empty` | `below threshold (best 0.42)` |
| candidates pass the threshold, every one breaks an entity constraint or has no value | null | `invalid` | the first violation |
| two qualifying candidates with **different values** whose scores are within 0.10 | null | `ambiguous` | `"7 PM" vs "8 PM"` |
| the best qualifying candidate breaks a slot constraint | the value | `needs_confirmation` | the violation, e.g. `max 20` |
| otherwise | the best value | `filled` | null |

- `confidence` is the chosen (or best) candidate's score.
- `rejected` lists every other candidate with its reason; nothing is dropped silently.
- `type` is the value's entity type.

### 5. `modification_field` (decision #4: derived, not classified)

For an intent with role slots, each filled `previous_value` / `new_value` names a field: the entity, among `modification_field`'s allowed values, whose type matches the value's type. So number → `party_size`, date → `booking_date`, time → `booking_time`, and likewise for email, phone and `customer_name`. A date and a time in one request give two labels. Text (`special_request`) is matched only when it is the only text-typed field.

## Evaluation

`python -m app.slots` also reports **end-to-end values** per slot on eval. The intent is the gold one. The gold value is the annotation's `normalized`, or its text for person/text, compared with the resolved `SlotValue.value`. It also reports the state counts.

## Non-goals

- Using the predicted intent (Phase 8 wiring). The intent is an input here.
- Changing `reservation.modify`'s slots (owner undecided).
