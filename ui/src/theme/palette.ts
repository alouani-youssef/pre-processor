import type { Ontology } from '../api/types'

export const ENTITY_PALETTE: string[] = [
  '#2563eb', // blue
  '#dc2626', // red
  '#16a34a', // green
  '#d97706', // amber
  '#7c3aed', // violet
  '#0891b2', // cyan
  '#db2777', // pink
  '#65a30d', // lime
  '#ea580c', // orange
  '#4f46e5', // indigo
  '#0d9488', // teal
  '#92400e', // brown
]

export const UNKNOWN_COLOR = '#9ca3af'

export function entityColor(ontology: Ontology, entityType: string): string {
  const index = ontology.entities.findIndex((e) => e.name === entityType)
  return index < 0 ? UNKNOWN_COLOR : ENTITY_PALETTE[index % ENTITY_PALETTE.length]
}
