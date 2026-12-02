import styles from './DataView.module.css'

interface Props {
  items: [string, number][]
  selected: string | null
  filter: string
  onSelect: (intent: string) => void
}

export function IntentSidebar({ items, selected, filter, onSelect }: Props) {
  const q = filter.trim().toLowerCase()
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
              <span className={styles.sideName}>{name}</span>
              <span className={styles.count}>{n}</span>
            </button>
          </li>
        ))}
    </ul>
  )
}
