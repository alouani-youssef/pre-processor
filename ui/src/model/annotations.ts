import type { StudioLabel, StudioSpan } from '../api/types'

export type Span = StudioSpan
export type Label = StudioLabel

export type Segment = {
  text: string
  /** code-point offsets */
  start: number
  end: number
  spans: StudioSpan[]
  /** true when the segment belongs to an overlap group (size > 1) */
  grouped: boolean
}

/** Connected components of spans whose [start, end) ranges intersect. */
function overlapGroups(spans: StudioSpan[]): number[] {
  const parent = spans.map((_, i) => i)
  const find = (i: number): number => (parent[i] === i ? i : (parent[i] = find(parent[i])))
  for (let i = 0; i < spans.length; i++) {
    for (let j = i + 1; j < spans.length; j++) {
      if (spans[i].start < spans[j].end && spans[j].start < spans[i].end) {
        parent[find(i)] = find(j)
      }
    }
  }
  return spans.map((_, i) => find(i))
}

export function segment(text: string, allSpans: StudioSpan[]): Segment[] {
  const chars = Array.from(text)
  const spans = allSpans.filter((s) => !s.invalid)
  const groupOf = overlapGroups(spans)
  const groupSize = new Map<number, number>()
  for (const g of groupOf) groupSize.set(g, (groupSize.get(g) ?? 0) + 1)

  const cuts = new Set<number>([0, chars.length])
  for (const s of spans) {
    cuts.add(Math.max(0, Math.min(chars.length, s.start)))
    cuts.add(Math.max(0, Math.min(chars.length, s.end)))
  }
  const points = [...cuts].sort((a, b) => a - b)

  const segments: Segment[] = []
  for (let k = 0; k < points.length - 1; k++) {
    const start = points[k]
    const end = points[k + 1]
    const covering: number[] = []
    spans.forEach((s, i) => {
      if (s.start <= start && s.end >= end) covering.push(i)
    })
    segments.push({
      text: chars.slice(start, end).join(''),
      start,
      end,
      spans: covering.map((i) => spans[i]),
      grouped: covering.some((i) => (groupSize.get(groupOf[i]) ?? 0) > 1),
    })
  }
  return segments
}

/** Spans that end at this segment, so the name tag goes after them. */
export function spanEndsAt(seg: Segment): StudioSpan[] {
  return seg.spans.filter((s) => s.end === seg.end)
}
