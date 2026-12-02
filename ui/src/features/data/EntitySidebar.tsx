import type { Ontology } from '../../api/types'
import { entityColor } from '../../theme/palette'
import styles from './DataView.module.css'

interface Props {
  ontology: Ontology
  counts: Map<string, number>
  selected: string
  filter: string
  onSelect: (entity: string) => void
}

export function EntitySidebar({ ontology, counts, selected, filter, onSelect }: Props) {
  const q = filter.trim().toLowerCase()
  const items = ontology.entities.filter((e) => e.name.toLowerCase().includes(q))
  return (
    <ul className={styles.sideList}>
      {items.map((e) => (
        <li key={e.name}>
          <button
            type="button"
            className={e.name === selected ? `${styles.sideItem} ${styles.selected}` : styles.sideItem}
            onClick={() => onSelect(e.name)}
          >
            <span>
              <span className={styles.dotInline} style={{ background: entityColor(ontology, e.name) }} />
              {e.name} <span className="muted">{e.type}</span>
            </span>
            <span className={styles.count}>{counts.get(e.name) ?? 0}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}
