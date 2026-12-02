import type { Ontology, StudioExample, StudioIssue } from '../../api/types'
import { entityCounts, intentCounts, issuesByExample, tagLegend } from './dataSelectors'

const ontology: Ontology = {
  version: 1,
  languages: ['en'],
  thresholds: {},
  intents: [{ name: 'reservation.create' }, { name: 'reservation.modify' }],
  entities: [
    { name: 'party_size', type: 'number' },
    { name: 'booking_reference', type: 'string' },
    { name: 'booking_date', type: 'date' },
  ],
  labels: [],
  slots: {
    'reservation.modify': [
      { name: 'booking_reference', accepted_entities: ['booking_reference'], required: true },
      { name: 'previous_value', accepted_entities: ['party_size', 'booking_date'] },
      { name: 'new_value', accepted_entities: ['party_size', 'booking_date'] },
    ],
  },
}

const ex = (id: string, intent: string, spans: StudioExample['spans'] = []): StudioExample => ({
  id,
  text: 'hello world',
  intent,
  spans,
  labels: [],
})

describe('tagLegend', () => {
  it('lists distinct accepted entities in slot order with sequential indexes', () => {
    expect(tagLegend(ontology, 'reservation.modify')).toEqual([
      { index: 0, entity: 'booking_reference' },
      { index: 1, entity: 'party_size' },
      { index: 2, entity: 'booking_date' },
    ])
  })

  it('falls back to every entity for an intent without slots', () => {
    expect(tagLegend(ontology, 'none').map((t) => t.entity)).toEqual([
      'party_size',
      'booking_reference',
      'booking_date',
    ])
  })
})

describe('intentCounts', () => {
  it('keeps ontology order, then none, then unknown intents', () => {
    const counts = intentCounts(
      [ex('1', 'none'), ex('2', 'reservation.modify'), ex('3', 'mystery'), ex('4', 'none')],
      ontology,
    )
    expect([...counts]).toEqual([
      ['reservation.create', 0],
      ['reservation.modify', 1],
      ['none', 2],
      ['mystery', 1],
    ])
  })

  it('omits none when the data has none', () => {
    expect([...intentCounts([], ontology).keys()]).toEqual(['reservation.create', 'reservation.modify'])
  })
})

describe('entityCounts', () => {
  it('counts valid spans only', () => {
    const counts = entityCounts([
      ex('1', 'a', [
        { type: 'party_size', value: '3', start: 0, end: 1 },
        { type: 'party_size', value: '4', start: 2, end: 3, invalid: true },
      ]),
      ex('2', 'a', [{ type: 'party_size', value: '5', start: 0, end: 1 }]),
    ])
    expect(counts.get('party_size')).toBe(2)
  })
})

describe('issuesByExample', () => {
  it('groups by example id and skips issues without one', () => {
    const issues: StudioIssue[] = [
      { severity: 'error', code: 'a', example_id: '1', message: 'm1' },
      { severity: 'warning', code: 'b', example_id: '1', message: 'm2' },
      { severity: 'warning', code: 'c', example_id: null, message: 'm3' },
    ]
    const map = issuesByExample(issues)
    expect(map.get('1')).toHaveLength(2)
    expect(map.size).toBe(1)
  })
})
