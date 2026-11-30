"""Slot resolution and states (layer 5; design: 2026-11-30-slot-resolution-design.md).

Tagged spans become slot values: a typed span takes the value of the extractor entity it
overlaps, a person/text span keeps its words. The best candidate that passes the entity
constraints and the slot threshold wins; every other candidate is kept with its reason.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.core.contracts import (
    Entity,
    EntityDefinition,
    MessageLabel,
    ProcessingContext,
    RejectedCandidate,
    SlotDefinition,
    SlotStatus,
    SlotValue,
    UseCase,
)
from app.extraction.constraints import violations

from .tagger import TaggedSpan

AMBIGUITY_MARGIN = 0.10
_FREE_TEXT = ("person", "text")
MODIFICATION_FIELD = "modification_field"


@dataclass
class ResolvedSlots:
    slots: dict[str, SlotValue] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    labels: list[MessageLabel] = field(default_factory=list)


@dataclass
class _Candidate:
    span: TaggedSpan
    field: str  # the ontology entity it fills (for a role slot: the changed field)
    type: str
    value: Any
    entity_violations: list[str]
    slot_violations: list[str]

    @property
    def score(self) -> float:
        return self.span.score

    def rejected(self, reason: str) -> RejectedCandidate:
        return RejectedCandidate(
            value=self.value,
            start=self.span.start,
            end=self.span.end,
            confidence=self.score,
            reason=reason,
        )


def _overlap(a: TaggedSpan, e: Entity) -> int:
    return max(0, min(a.end, e.end) - max(a.start, e.start))


def _best_entity(
    span: TaggedSpan, entities: Sequence[Entity], types: set[str], prefer_endpoints: bool
) -> Entity | None:
    found = [e for e in entities if e.type in types and _overlap(span, e) > 0]
    if not found:
        return None

    def rank(e: Entity) -> tuple[int, int, int, int, int]:
        exact = 1 if (e.start, e.end) == (span.start, span.end) else 0
        # A bare digit ("de 6 à 4") is a number; Duckling's reading of it as 06:00 is not.
        plausible = 0 if e.type in ("time", "date") and e.raw.strip().isdigit() else 1
        endpoint = 1 if prefer_endpoints and e.metadata.get("part") == "endpoint" else 0
        excess = (e.end - e.start) - _overlap(span, e)  # prefer the entity that fits the span
        return (exact, plausible, endpoint, _overlap(span, e), -excess)

    return max(found, key=rank)


def _candidate(
    span: TaggedSpan,
    slot: SlotDefinition,
    defs: dict[str, EntityDefinition],
    entities: Sequence[Entity],
    ctx: ProcessingContext,
) -> _Candidate:
    if slot.accepts_roles:
        fields = [defs[n] for n in slot.accepted_entities if n in defs]
        typed: set[str] = {str(d.type) for d in fields} - set(_FREE_TEXT)
        entity = _best_entity(span, entities, typed, prefer_endpoints=True)
        if entity is not None:
            target = next(d for d in fields if d.type == entity.type)
        else:  # no typed value: the words themselves, for a person/text field
            free = [d for d in fields if d.type in _FREE_TEXT]
            target = free[0] if len(free) == 1 else EntityDefinition(name=slot.name, type="text")
    else:
        target = defs[span.slot]
        entity = (
            None
            if target.type in _FREE_TEXT
            else _best_entity(span, entities, {target.type}, prefer_endpoints=False)
        )

    if target.type in _FREE_TEXT:
        value: Any = span.text
        checked = Entity(
            type=target.type,
            raw=span.text,
            value=span.text,
            start=span.start,
            end=span.end,
            extractor="slot_tagger",
        )
        entity_violations = violations(checked, target, ctx) if target.constraints else []
    elif entity is None:
        return _Candidate(
            span, target.name, target.type, None, [f'no {target.type} value in "{span.text}"'], []
        )
    else:
        value, checked = entity.value, entity
        entity_violations = list(entity.metadata.get("fits", {}).get(target.name, []))

    slot_violations: list[str] = []
    if slot.constraints:
        business = EntityDefinition.model_validate(
            {
                "name": target.name,
                "type": target.type,
                "constraints": slot.constraints,
                "allowed_values": target.allowed_values,
            }
        )
        slot_violations = violations(checked, business, ctx)
    return _Candidate(span, target.name, target.type, value, entity_violations, slot_violations)


def _choose(
    cands: list[_Candidate], threshold: float, required: bool, slot_type: str
) -> tuple[SlotValue, _Candidate | None]:
    absent = SlotStatus.MISSING if required else SlotStatus.EMPTY
    if not cands:
        return SlotValue(
            type=slot_type, required=required, status=absent, reason="not mentioned"
        ), None
    ordered = sorted(cands, key=lambda c: -c.score)
    above = [c for c in ordered if c.score >= threshold]
    rejected = [c.rejected(f"below threshold {threshold:.2f}") for c in ordered if c not in above]
    if not above:
        return SlotValue(
            type=slot_type,
            required=required,
            status=absent,
            confidence=ordered[0].score,
            reason=f"below threshold (best {ordered[0].score:.2f})",
            rejected=rejected,
        ), None

    valid = [c for c in above if c.value is not None and not c.entity_violations]
    invalid = [c for c in above if c not in valid]
    rejected += [c.rejected(c.entity_violations[0]) for c in invalid]
    if not valid:
        return SlotValue(
            type=invalid[0].type,
            required=required,
            status=SlotStatus.INVALID,
            confidence=invalid[0].score,
            reason=invalid[0].entity_violations[0],
            rejected=rejected,
        ), None

    best, others = valid[0], valid[1:]
    rivals = [
        c for c in others if c.value != best.value and best.score - c.score <= AMBIGUITY_MARGIN
    ]
    if rivals:
        rejected += [c.rejected("ambiguous") for c in (best, *rivals)]
        rejected += [
            c.rejected("lower confidence than the chosen value") for c in others if c not in rivals
        ]
        return SlotValue(
            type=best.type,
            required=required,
            status=SlotStatus.AMBIGUOUS,
            confidence=best.score,
            reason=f'"{best.span.text}" vs "{rivals[0].span.text}"',
            rejected=rejected,
        ), None
    rejected += [c.rejected("lower confidence than the chosen value") for c in others]
    status = SlotStatus.NEEDS_CONFIRMATION if best.slot_violations else SlotStatus.FILLED
    return SlotValue(
        value=best.value,
        type=best.type,
        required=required,
        status=status,
        source="entity",
        confidence=best.score,
        reason=best.slot_violations[0] if best.slot_violations else None,
        rejected=rejected,
    ), best


def _slot_type(slot: SlotDefinition, defs: dict[str, EntityDefinition]) -> str:
    types = sorted({defs[n].type for n in slot.accepted_entities if n in defs})
    return types[0] if len(types) == 1 else "mixed"


def resolve_slots(
    intent: str,
    spans: Sequence[TaggedSpan],
    entities: Sequence[Entity],
    use_case: UseCase,
    ctx: ProcessingContext,
) -> ResolvedSlots:
    defs = {d.name: d for d in use_case.entities}
    threshold = use_case.thresholds.slot
    out = ResolvedSlots()
    changed: list[str] = []
    for slot in use_case.slots_for(intent):
        accepted = {slot.name} if slot.accepts_roles else set(slot.accepted_entities)
        cands = [_candidate(s, slot, defs, entities, ctx) for s in spans if s.slot in accepted]
        slot_type = _slot_type(slot, defs)
        if not slot.accepts_roles:
            value, _ = _choose(cands, threshold, slot.required, slot_type)
        else:
            value = _choose_per_field(cands, threshold, slot.required, slot_type, changed)
        out.slots[slot.name] = value
        if value.status == SlotStatus.MISSING:
            out.missing.append(slot.name)

    label = next((lb for lb in use_case.labels if lb.name == MODIFICATION_FIELD), None)
    if label is not None:
        for name in dict.fromkeys(changed):
            if name in label.allowed_values:
                out.labels.append(MessageLabel(name=MODIFICATION_FIELD, value=name))
    return out


def _choose_per_field(
    cands: list[_Candidate], threshold: float, required: bool, slot_type: str, changed: list[str]
) -> SlotValue:
    """A before/after slot may change several fields at once ("to Saturday at 9 PM"): the
    candidates of different fields do not compete. One field gives its value; several give
    {field: value}."""
    by_field: dict[str, list[_Candidate]] = {}
    for c in cands:
        by_field.setdefault(c.field, []).append(c)
    if len(by_field) <= 1:
        value, best = _choose(cands, threshold, required, slot_type)
        if best is not None:
            changed.append(best.field)
        return value
    results = {f: _choose(group, threshold, required, slot_type) for f, group in by_field.items()}
    chosen = {f: (v, b) for f, (v, b) in results.items() if b is not None}
    if not chosen:  # nothing usable in any field: report the strongest field's state
        return max((v for v, _ in results.values()), key=lambda v: v.confidence or 0.0)
    changed.extend(chosen)
    rejected = [r for v, _ in results.values() for r in v.rejected]
    statuses = {v.status for v, _ in chosen.values()}
    return SlotValue(
        value={f: v.value for f, (v, _) in chosen.items()},
        type="+".join(sorted({b.type for _, b in chosen.values() if b is not None})),
        required=required,
        status=SlotStatus.NEEDS_CONFIRMATION
        if SlotStatus.NEEDS_CONFIRMATION in statuses
        else SlotStatus.FILLED,
        source="entity",
        confidence=min(v.confidence or 0.0 for v, _ in chosen.values()),
        reason=next((v.reason for v, _ in chosen.values() if v.reason), None),
        rejected=rejected,
    )
