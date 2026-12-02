import type { Ontology } from '../../api/types'
import { entityColor } from '../../theme/palette'
import styles from './DataView.module.css'

interface Props {
  ontology: Ontology
  items: [string, number][]
  selected: string | null
  filter: string
  onSelect: (entity: string) => void
}

export function EntitySidebar({ ontology, items, selected, filter, onSelect }: Props) {
  const q = filter.trim().toLowerCase()
  const typeOf = new Map(ontology.entities.map((e) => [e.name, e.type]))
  return (
    <ul className={styles.sideList}>
      {items
        .filter(([name]) => name.toLowerCase().includes(q))
        .map(([name, n]) => (
          <li key={name}>
            <button
              type="button"
              aria-pressed={name === selected}
              className={name === selected ? `${styles.sideItem} ${styles.selected}` : styles.sideItem}
              onClick={() => onSelect(name)}
            >
              <span className={styles.sideName}>
                <span className={styles.dotInline} style={{ background: entityColor(ontology, name) }} />
                {name} {typeOf.has(name) && <span className="muted">{typeOf.get(name)}</span>}
              </span>
              <span className={styles.count}>{n}</span>
            </button>
          </li>
        ))}
    </ul>
  )
}
