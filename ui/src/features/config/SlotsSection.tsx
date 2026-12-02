import type { Ontology } from '../../api/types'
import { SlotPanel } from '../data/SlotPanel'
import styles from './Config.module.css'

export function SlotsSection({ ontology }: { ontology: Ontology }) {
  return (
    <section className={styles.section}>
      <h2>Slots</h2>
      {ontology.intents.map((intent) => (
        <div key={intent.name} className={styles.slotGroup}>
          <h3>{intent.name}</h3>
          <SlotPanel ontology={ontology} intent={intent.name} />
        </div>
      ))}
    </section>
  )
}
