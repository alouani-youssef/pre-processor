import type { Ontology } from '../../api/types'
import { entityColor } from '../../theme/palette'
import styles from './Panels.module.css'

export function EntityPanel({ ontology, entity }: { ontology: Ontology; entity: string }) {
  const def = ontology.entities.find((e) => e.name === entity)
  if (!def) return <p className="muted">Unknown entity.</p>
  const constraints = def.constraints && Object.keys(def.constraints).length > 0 ? def.constraints : null
  const allowed = def.allowed_values ?? []
  const aliases = Object.entries(def.aliases ?? {})

  return (
    <div className={styles.item}>
      <div className={styles.head}>
        <span className={styles.dot} style={{ background: entityColor(ontology, def.name) }} />
        <strong>{def.name}</strong>
      </div>
      {def.description && <div className={styles.meta}>{def.description}</div>}
      <div className={styles.meta}>type: {def.type}</div>
      {def.extractor_hint && (
        <div className={styles.meta}>
          extractor hint: <span>{def.extractor_hint}</span>
        </div>
      )}
      {constraints && (
        <div className={styles.meta}>
          constraints:{' '}
          {Object.entries(constraints)
            .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
            .join(', ')}
        </div>
      )}
      {allowed.length > 0 && (
        <div className={styles.chips}>
          {allowed.map((v) => (
            <span key={v} className={styles.chip}>
              {v}
            </span>
          ))}
        </div>
      )}
      {aliases.map(([lang, map]) => (
        <details key={lang} className={styles.meta}>
          <summary>aliases ({lang})</summary>
          <ul className={styles.aliases}>
            {Object.entries(map).map(([alias, canonical]) => (
              <li key={alias}>
                {alias} → {canonical}
              </li>
            ))}
          </ul>
        </details>
      ))}
    </div>
  )
}
