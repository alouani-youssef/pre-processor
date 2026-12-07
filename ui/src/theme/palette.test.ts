import { entityColor, ENTITY_PALETTE } from './palette'
import type { Ontology } from '../api/types'

const ontology = {
  name: 'uc',
  version: 1,
  languages: ['en'],
  intents: [],
  labels: [],
  slots: {},
  thresholds: {},
  entities: [
    { name: 'party_size', type: 'number' },
    { name: 'booking_date', type: 'date' },
  ],
} as Ontology

describe('entityColor', () => {
  it('gives the same type the same colour', () => {
    expect(entityColor(ontology, 'party_size')).toBe(entityColor(ontology, 'party_size'))
  })
  it('gives the first two entities different colours', () => {
    expect(entityColor(ontology, 'party_size')).not.toBe(entityColor(ontology, 'booking_date'))
    expect(entityColor(ontology, 'party_size')).toBe(ENTITY_PALETTE[0])
  })
  it('gives an unknown type grey', () => {
    expect(entityColor(ontology, 'nope')).toBe('#9ca3af')
  })
  it('wraps around the palette', () => {
    const many = {
      ...ontology,
      entities: Array.from({ length: 14 }, (_, i) => ({ name: `e${i}`, type: 'text' })),
    } as Ontology
    expect(entityColor(many, 'e12')).toBe(ENTITY_PALETTE[0])
  })
})
