import type { StudioLabel, StudioSpan } from '../api/types'

export type Span = StudioSpan
export type Label = StudioLabel

export type Segment = {
  text: string
  /** code-point offsets */
  start: number
  end: number
  spans: StudioSpan[]
  /** stacking depth of each span in `spans`, stable across all segments of the text */
  depths: number[]
  /** true when the segment belongs to an overlap group (size > 1) */
  grouped: boolean
  /** true when the segment lies inside a search match */
  marked: boolean
}

/** A code-point range `[start, end)`. */
export type Range = [number, number]

/** Non-overlapping, case-insensitive matches of `q` in `text`, as code-point ranges. */
export function findMatches(text: string, q: string): Range[] {
  const needle = Array.from(q.toLowerCase())
  if (needle.length === 0) return []
  const chars = Array.from(text).map((c) => c.toLowerCase())
  const found: Range[] = []
  for (let i = 0; i + needle.length <= chars.length; ) {
    if (needle.every((c, k) => chars[i + k] === c)) {
      found.push([i, i + needle.length])
      i += needle.length
    } else i++
  }
  return found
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

/**
 * Stable stacking depth per span: greedy interval colouring, earliest start first
 * (longer first on ties), each span taking the lowest depth not used by an
 * overlapping span already placed.
 */
function spanDepths(spans: StudioSpan[]): number[] {
  const order = spans.map((_, i) => i).sort((a, b) => spans[a].start - spans[b].start || spans[b].end - spans[a].end || a - b)
  const depths: number[] = spans.map(() => 0)
  const placed: number[] = []
  for (const i of order) {
    const used = new Set(
      placed.filter((j) => spans[i].start < spans[j].end && spans[j].start < spans[i].end).map((j) => depths[j]),
    )
    let d = 0
    while (used.has(d)) d++
    depths[i] = d
    placed.push(i)
  }
  return depths
}

export function segment(text: string, allSpans: StudioSpan[], marks: Range[] = []): Segment[] {
  const chars = Array.from(text)
  const spans = allSpans.filter((s) => !s.invalid)
  const groupOf = overlapGroups(spans)
  const depthOf = spanDepths(spans)
  const groupSize = new Map<number, number>()
  for (const g of groupOf) groupSize.set(g, (groupSize.get(g) ?? 0) + 1)

  const cuts = new Set<number>([0, chars.length])
  for (const s of spans) {
    cuts.add(Math.max(0, Math.min(chars.length, s.start)))
    cuts.add(Math.max(0, Math.min(chars.length, s.end)))
  }
  for (const [a, b] of marks) {
    cuts.add(Math.max(0, Math.min(chars.length, a)))
    cuts.add(Math.max(0, Math.min(chars.length, b)))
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
      depths: covering.map((i) => depthOf[i]),
      grouped: covering.some((i) => (groupSize.get(groupOf[i]) ?? 0) > 1),
      marked: marks.some(([a, b]) => a <= start && b >= end),
    })
  }
  return segments
}

/** Spans that end at this segment, so the name tag goes after them. */
export function spanEndsAt(seg: Segment): StudioSpan[] {
  return seg.spans.filter((s) => s.end === seg.end)
}
