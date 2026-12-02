import type { Ontology, StudioExample, StudioIssue } from '../../api/types'

/** Soft per-language utterance targets (from ROADMAP.md). */
export const UTTERANCE_TARGET: Record<'train' | 'eval', number> = { train: 40, eval: 20 }

export const NONE_INTENT = 'none'

/**
 * Utterance count per intent: ontology intents first (ontology order, zero
 * counts included), then `none` if present in the data, then unknown intents.
 */
export function intentCounts(examples: StudioExample[], ontology: Ontology): Map<string, number> {
  const counts = new Map<string, number>()
  for (const intent of ontology.intents) counts.set(intent.name, 0)
  const found = new Map<string, number>()
  for (const ex of examples) found.set(ex.intent, (found.get(ex.intent) ?? 0) + 1)

  if (!counts.has(NONE_INTENT) && found.has(NONE_INTENT)) counts.set(NONE_INTENT, 0)
  for (const [intent, n] of found) {
    counts.set(intent, n)
  }
  return counts
}

/** Valid span count per entity type. */
export function entityCounts(examples: StudioExample[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const ex of examples) {
    for (const span of ex.spans) {
      if (span.invalid) continue
      counts.set(span.type, (counts.get(span.type) ?? 0) + 1)
    }
  }
  return counts
}

/**
 * Numbered entities the intent's slots accept, in slot order. Intents without
 * slots (e.g. `none`) fall back to every ontology entity. Future keyboard
 * shortcuts use this same list.
 */
export function tagLegend(ontology: Ontology, intent: string): { index: number; entity: string }[] {
  const slots = ontology.slots?.[intent] ?? []
  const names: string[] = []
  if (slots.length === 0) {
    for (const e of ontology.entities) names.push(e.name)
  } else {
    for (const slot of slots) {
      for (const name of slot.accepted_entities ?? []) {
        if (!names.includes(name)) names.push(name)
      }
    }
  }
  return names.map((entity, index) => ({ index, entity }))
}

export function issuesByExample(issues: StudioIssue[]): Map<string, StudioIssue[]> {
  const map = new Map<string, StudioIssue[]>()
  for (const issue of issues) {
    if (issue.example_id == null) continue
    const list = map.get(issue.example_id)
    if (list) list.push(issue)
    else map.set(issue.example_id, [issue])
  }
  return map
}
