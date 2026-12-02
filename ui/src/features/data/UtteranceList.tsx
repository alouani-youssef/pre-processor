import type { Ontology, StudioExample, StudioIssue } from '../../api/types'
import { entityColor } from '../../theme/palette'
import { AnnotatedText } from './AnnotatedText'
import styles from './DataView.module.css'

interface Props {
  examples: StudioExample[]
  ontology: Ontology
  issues: Map<string, StudioIssue[]>
  /** Group by intent under h3 headings (entity view). */
  groupByIntent?: boolean
}

export function UtteranceList({ examples, ontology, issues, groupByIntent = false }: Props) {
  const colorOf = (type: string) => entityColor(ontology, type)
  let n = 0
  const row = (ex: StudioExample, index: number) => {
    n += 1
    const found = issues.get(ex.id) ?? []
    const message = found.map((i) => i.message).join('\n')
    return (
      <li key={`${ex.id}#${index}`} className={styles.row}>
        <span className={styles.num}>{n}</span>
        <div className={styles.body}>
          <AnnotatedText text={ex.text} spans={ex.spans} labels={ex.labels} colorOf={colorOf} />
          <span className={styles.id}>{ex.id}</span>
        </div>
        {found.length > 0 && (
          <span
            className={found.some((i) => i.severity === 'error') ? styles.markError : styles.markWarning}
            title={message}
            aria-label={message}
          >
            !
          </span>
        )}
      </li>
    )
  }

  if (!groupByIntent) return <ol className={styles.rows}>{examples.map(row)}</ol>

  const groups = new Map<string, StudioExample[]>()
  for (const ex of examples) {
    const g = groups.get(ex.intent)
    if (g) g.push(ex)
    else groups.set(ex.intent, [ex])
  }
  const order = [
    ...ontology.intents.map((i) => i.name).filter((name) => groups.has(name)),
    ...[...groups.keys()].filter((name) => !ontology.intents.some((i) => i.name === name)),
  ]
  return (
    <div>
      {order.map((intent) => (
        <section key={intent}>
          <h3 className={styles.groupTitle}>{intent}</h3>
          <ol className={styles.rows}>{groups.get(intent)!.map(row)}</ol>
        </section>
      ))}
    </div>
  )
}
