import type { Ontology } from '../../api/types'
import { facetList, tagLegend } from './dataSelectors'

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

describe('facetList', () => {
  it('keeps the given order, then extra values, then a stale selection with 0', () => {
    expect(facetList(['a', 'b'], { b: 2, none: 1 }, 'gone')).toEqual([
      ['a', 0],
      ['b', 2],
      ['none', 1],
      ['gone', 0],
    ])
    expect(facetList([], undefined, null)).toEqual([])
  })
})
