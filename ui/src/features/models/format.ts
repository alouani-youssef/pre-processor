export const DASH = '—'

/** 0.9185 -> "91.9%"; anything that is not a finite number -> "—". */
export function pct(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? `${(v * 100).toFixed(1)}%` : DASH
}

export function count(v: unknown): string {
  return typeof v === 'number' && Number.isFinite(v) ? String(v) : DASH
}

export function text(v: unknown): string {
  return v === null || v === undefined || v === '' ? DASH : String(v)
}

export function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

/** Fill in f1 from precision/recall when the report omits it. */
export function withF1<T extends { precision?: number; recall?: number; f1?: number }>(row: T): T {
  if (typeof row.f1 === 'number' || typeof row.precision !== 'number' || typeof row.recall !== 'number') return row
  const sum = row.precision + row.recall
  return { ...row, f1: sum === 0 ? 0 : (2 * row.precision * row.recall) / sum }
}
