import { useState } from 'react'
import type { Ontology } from '../../api/types'
import { SlotPanel } from '../data/SlotPanel'
import styles from './Config.module.css'

export function SlotsSection({ ontology }: { ontology: Ontology }) {
  const [filter, setFilter] = useState('')
  const q = filter.trim().toLowerCase()
  const intents = ontology.intents.filter((i) => i.name.toLowerCase().includes(q))
  return (
    <section className={styles.section}>
      <div className={styles.sectionHead}>
        <h2>Slots</h2>
        <input
          type="search"
          className={styles.filter}
          placeholder="Filter by intent…"
          aria-label="Filter intents"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
        />
      </div>
      {intents.length === 0 && <p className="muted">No intent matches.</p>}
      <div className={styles.slotGrid}>
        {intents.map((intent) => (
          <div key={intent.name} className={styles.slotGroup}>
            <h3>{intent.name}</h3>
            <SlotPanel ontology={ontology} intent={intent.name} />
          </div>
        ))}
      </div>
    </section>
  )
}
