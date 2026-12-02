import type { Ontology } from '../../api/types'

/** Soft per-language utterance targets (from ROADMAP.md). */
export const UTTERANCE_TARGET: Record<'train' | 'eval', number> = { train: 40, eval: 20 }

/**
 * Sidebar / dropdown entries: `order` first (zero counts included), then other values
 * the server counted, then a selected value missing from both (a stale link) with 0,
 * so it can still be seen and cleared.
 */
export function facetList(order: string[], counts: Record<string, number> | undefined, selected: string | null): [string, number][] {
  const items = new Map<string, number>()
  for (const name of order) items.set(name, counts?.[name] ?? 0)
  for (const [name, n] of Object.entries(counts ?? {})) items.set(name, n)
  if (selected !== null && !items.has(selected)) items.set(selected, 0)
  return [...items]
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
