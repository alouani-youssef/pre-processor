import { describe, expect, it } from 'vitest'
import type { StudioSpan } from '../api/types'
import { findMatches, segment, spanEndsAt } from './annotations'

const sp = (type: string, start: number, end: number, extra: Partial<StudioSpan> = {}): StudioSpan => ({
  type,
  value: '',
  start,
  end,
  ...extra,
})
const join = (segs: { text: string }[]) => segs.map((s) => s.text).join('')

describe('segment', () => {
  it('no spans', () => {
    const segs = segment('hello world', [])
    expect(segs).toHaveLength(1)
    expect(segs[0].text).toBe('hello world')
    expect(segs[0].spans).toEqual([])
    expect(join(segs)).toBe('hello world')
  })

  it('single span', () => {
    const text = 'go to paris now'
    const segs = segment(text, [sp('destination', 6, 11)])
    expect(segs.map((s) => s.text)).toEqual(['go to ', 'paris', ' now'])
    expect(segs[1].grouped).toBe(false)
    expect(segs[1].spans).toHaveLength(1)
    expect(join(segs)).toBe(text)
  })

  it('adjacent spans are not grouped', () => {
    const text = 'abcd'
    const segs = segment(text, [sp('a', 0, 2), sp('b', 2, 4)])
    expect(segs).toHaveLength(2)
    expect(segs.every((s) => !s.grouped)).toBe(true)
    expect(join(segs)).toBe(text)
  })

  it('overlap', () => {
    const text = 'a'.repeat(26) + 'tomorrow at 8 PM'
    const segs = segment(text, [sp('date', 26, 42), sp('time', 26, 42)])
    expect(segs).toHaveLength(2)
    expect(segs[1].spans).toHaveLength(2)
    expect(segs[1].grouped).toBe(true)
    expect(segs[0].grouped).toBe(false)
    expect(join(segs)).toBe(text)
  })

  it('nested', () => {
    const text = '0123456789'
    const segs = segment(text, [sp('outer', 0, 10), sp('inner', 3, 5)])
    expect(segs.map((s) => s.text)).toEqual(['012', '34', '56789'])
    expect(segs.every((s) => s.grouped)).toBe(true)
    expect(join(segs)).toBe(text)
  })

  it('span at end of text', () => {
    const text = 'go to paris'
    const segs = segment(text, [sp('destination', 6, 11)])
    expect(segs.map((s) => s.text)).toEqual(['go to ', 'paris'])
    expect(segs[1].spans).toHaveLength(1)
    expect(join(segs)).toBe(text)
  })

  it('astral', () => {
    const text = '😀 book for Zoé'
    const segs = segment(text, [sp('person', 11, 14)])
    expect(segs[segs.length - 1].text).toBe('Zoé')
    expect(segs[segs.length - 1].spans).toHaveLength(1)
    expect(join(segs)).toBe(text)
  })

  it('invalid spans are skipped', () => {
    const text = 'go to paris'
    const segs = segment(text, [sp('destination', 6, 11, { invalid: true })])
    expect(segs).toHaveLength(1)
    expect(segs[0].spans).toEqual([])
    expect(join(segs)).toBe(text)
  })
})

describe('span depths', () => {
  it('gives nested spans consistent distinct depths across segments', () => {
    const segs = segment('0123456789', [sp('inner', 3, 5), sp('outer', 0, 10)])
    const depthOf = (seg: (typeof segs)[number], type: string) => seg.depths[seg.spans.findIndex((s) => s.type === type)]
    expect(segs.map((s) => depthOf(s, 'outer')).filter((d) => d !== undefined)).toEqual([0, 0, 0])
    expect(depthOf(segs[1], 'inner')).toBe(1)
  })

  it('distinguishes spans that overlap in a chain and reuses depth when they do not', () => {
    const segs = segment('0123456789', [sp('a', 0, 4), sp('b', 3, 7), sp('c', 6, 10)])
    const d: Record<string, number> = {}
    for (const seg of segs) seg.spans.forEach((s, i) => {
      expect(d[s.type] ?? seg.depths[i]).toBe(seg.depths[i])
      d[s.type] = seg.depths[i]
    })
    expect(d.a).not.toBe(d.b)
    expect(d.b).not.toBe(d.c)
    expect(d.a).toBe(d.c)
  })
})

describe('spanEndsAt', () => {
  it('returns spans ending at the segment end', () => {
    const segs = segment('0123456789', [sp('outer', 0, 10), sp('inner', 3, 5)])
    expect(spanEndsAt(segs[1]).map((s) => s.type)).toEqual(['inner'])
    expect(spanEndsAt(segs[2]).map((s) => s.type)).toEqual(['outer'])
    expect(spanEndsAt(segs[0])).toEqual([])
  })
})

describe('findMatches', () => {
  it('finds case-insensitive matches as code-point ranges', () => {
    expect(findMatches('Go to Paris', 'paris')).toEqual([[6, 11]])
    expect(findMatches('aa aa', 'AA')).toEqual([
      [0, 2],
      [3, 5],
    ])
    expect(findMatches('anything', '')).toEqual([])
    expect(findMatches('😀 Paris', 'paris')).toEqual([[2, 7]])
  })
})

describe('search marks', () => {
  it('search marks with spans and astral text', () => {
    const text = '😀 to paris now'
    const marks = findMatches(text, 'paris')
    const segs = segment(text, [sp('city', 5, 10)], marks)
    expect(join(segs)).toBe(text)
    const paris = segs.find((s) => s.text === 'paris')!
    expect(paris.marked).toBe(true)
    expect(paris.spans.map((s) => s.type)).toEqual(['city'])
    expect(segs.filter((s) => s.text !== 'paris').every((s) => !s.marked)).toBe(true)
  })

  it('cuts a span at mark boundaries without breaking it', () => {
    const text = 'from Paris'
    const segs = segment(text, [sp('city', 5, 10)], findMatches(text, 'ar'))
    expect(segs.map((s) => [s.text, s.marked, s.spans.length])).toEqual([
      ['from ', false, 0],
      ['P', false, 1],
      ['ar', true, 1],
      ['is', false, 1],
    ])
  })
})
