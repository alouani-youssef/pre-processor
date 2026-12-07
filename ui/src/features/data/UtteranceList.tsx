import type { Ontology, StudioPageExample } from '../../api/types'
import { findMatches } from '../../model/annotations'
import { entityColor } from '../../theme/palette'
import { AnnotatedText } from './AnnotatedText'
import styles from './DataView.module.css'

interface Props {
  examples: StudioPageExample[]
  ontology: Ontology
  /** Index of the first example in the filtered list, for global row numbers. */
  offset: number
  /** Show each row's intent (when the list is not filtered by intent). */
  showIntent: boolean
  /** Search text to highlight. */
  q: string
}

export function UtteranceList({ examples, ontology, offset, showIntent, q }: Props) {
  const colorOf = (type: string) => entityColor(ontology, type)
  return (
    <ol className={styles.rows}>
      {examples.map((ex, i) => {
        const message = ex.issues.map((issue) => issue.message).join('\n')
        return (
          <li key={`${offset + i}#${ex.id}`} className={styles.row} aria-label={`Utterance ${ex.id}`}>
            <span className={styles.num}>{offset + i + 1}</span>
            <div className={styles.body}>
              <AnnotatedText text={ex.text} spans={ex.spans} labels={ex.labels} colorOf={colorOf} marks={findMatches(ex.text, q)} />
              <div className={styles.meta}>
                <span className={styles.id}>{ex.id || '(no id)'}</span>
                {showIntent && <span className={styles.intentChip}>{ex.intent}</span>}
              </div>
            </div>
            {ex.issues.length > 0 && (
              <span
                className={ex.issues.some((issue) => issue.severity === 'error') ? styles.markError : styles.markWarning}
                title={message}
                aria-label={message}
              >
                !
              </span>
            )}
          </li>
        )
      })}
    </ol>
  )
}
