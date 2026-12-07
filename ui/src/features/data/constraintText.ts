/** Compact `key: value, key: value` text for entity and slot constraints. */
export function constraintText(constraints: Record<string, unknown>): string {
  return Object.entries(constraints)
    .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join(', ')
}
