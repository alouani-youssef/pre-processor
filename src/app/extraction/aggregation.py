"""Combine candidates from every extractor (spec §4.5).

Duplicates are merged with provenance. A candidate overlapping a kept candidate from a
*different* extractor of strictly better rank loses, and is kept in `rejected` with the
reason. Candidates of one extractor never compete (Duckling's date and time parts, a
range and its ends), so the slot tagger still sees every reading.
"""

from collections.abc import Sequence

from app.core.contracts import Entity, RejectedEntity, ResolvedEntities

# Best first; "a|b" puts two keys on the same rank.
DEFAULT_PRECEDENCE: tuple[str, ...] = (
    "pattern.reference",
    "pattern.email",
    "pattern.phone",
    "pattern.rating",
    "dictionary.status",
    "duckling.date|duckling.time",
    "duckling.number",
)


def _key(entity: Entity) -> str:
    return f"duckling.{entity.type}" if entity.extractor == "duckling" else entity.extractor


def _ranks(precedence: Sequence[str]) -> dict[str, int]:
    return {key: rank for rank, tier in enumerate(precedence) for key in tier.split("|")}


def _overlap(a: Entity, b: Entity) -> bool:
    return a.start < b.end and b.start < a.end


def resolve(
    candidates: Sequence[Entity], precedence: Sequence[str] = DEFAULT_PRECEDENCE
) -> ResolvedEntities:
    ranks = _ranks(precedence)
    worst = len(precedence)

    def rank(e: Entity) -> int:
        return ranks.get(_key(e), worst)

    ordered = sorted(candidates, key=lambda e: (rank(e), -(e.end - e.start), e.start))

    merged: list[Entity] = []
    seen: dict[tuple[str, int, int, str], int] = {}
    for e in ordered:
        sig = (e.type, e.start, e.end, repr(e.value))
        if sig in seen:
            first = merged[seen[sig]]
            if first.extractor != e.extractor:
                also = [*first.metadata.get("also_found_by", []), e.extractor]
                merged[seen[sig]] = first.model_copy(
                    update={"metadata": {**first.metadata, "also_found_by": also}}
                )
            continue
        seen[sig] = len(merged)
        merged.append(e)

    kept: list[Entity] = []
    rejected: list[RejectedEntity] = []
    for e in merged:
        winner = next(
            (
                k
                for k in kept
                if k.extractor != e.extractor and rank(k) < rank(e) and _overlap(k, e)
            ),
            None,
        )
        if winner is None:
            kept.append(e)
        else:
            reason = f"overlaps {winner.type} '{winner.raw}' ({winner.extractor})"
            rejected.append(RejectedEntity(entity=e, reason=reason, beaten_by=winner))

    return ResolvedEntities(
        entities=sorted(kept, key=lambda e: (e.start, e.end)),
        rejected=sorted(rejected, key=lambda r: (r.entity.start, r.entity.end)),
    )
