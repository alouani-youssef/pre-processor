import type { Ontology } from '../../api/types'
import styles from './Config.module.css'

export function LabelsSection({ ontology }: { ontology: Ontology }) {
  return (
    <section className={styles.section}>
      <h2>Labels</h2>
      {ontology.labels.length === 0 && <p className={styles.muted}>No labels defined.</p>}
      {ontology.labels.map((label) => (
        <div key={label.name} className={styles.slotGroup}>
          <strong>{label.name}</strong>
          {label.description && <div className={styles.muted}>{label.description}</div>}
          <div className={styles.chips}>
            {label.allowed_values.map((v) => (
              <span key={v} className={styles.chip}>
                {v}
              </span>
            ))}
          </div>
          {label.groups && Object.keys(label.groups).length > 0 && (
            <details>
              <summary>groups</summary>
              <ul className={styles.aliases}>
                {Object.entries(label.groups).map(([group, values]) => (
                  <li key={group}>
                    {group}: {values.join(', ')}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      ))}
    </section>
  )
}
