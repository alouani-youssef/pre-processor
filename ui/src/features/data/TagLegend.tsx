import type { Ontology } from '../../api/types'
import { entityColor } from '../../theme/palette'
import { tagLegend } from './dataSelectors'
import styles from './DataView.module.css'

/** Display-only numbered entity chips (keyboard shortcuts come later). */
export function TagLegend({ ontology, intent }: { ontology: Ontology; intent: string }) {
  const tags = tagLegend(ontology, intent)
  if (tags.length === 0) return null
  return (
    <div className={styles.legend} aria-label="Tags">
      <span className="muted">Tags:</span>
      {tags.map((t) => (
        <span key={t.entity} className={styles.legendChip}>
          <span className={styles.legendIndex} style={{ background: entityColor(ontology, t.entity) }}>
            {t.index}
          </span>
          {t.entity}
        </span>
      ))}
    </div>
  )
}
