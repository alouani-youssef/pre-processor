import styles from './DataView.module.css'

interface Props {
  counts: Map<string, number>
  selected: string
  filter: string
  onSelect: (intent: string) => void
}

export function IntentSidebar({ counts, selected, filter, onSelect }: Props) {
  const q = filter.trim().toLowerCase()
  const items = [...counts].filter(([name]) => name.toLowerCase().includes(q))
  return (
    <ul className={styles.sideList}>
      {items.map(([name, n]) => (
        <li key={name}>
          <button
            type="button"
            className={name === selected ? `${styles.sideItem} ${styles.selected}` : styles.sideItem}
            onClick={() => onSelect(name)}
          >
            <span>{name}</span>
            <span className={styles.count}>{n}</span>
          </button>
        </li>
      ))}
    </ul>
  )
}
