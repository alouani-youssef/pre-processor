import type { Ontology } from '../../api/types'
import { Badge } from '../../components/Badge'
import { entityColor } from '../../theme/palette'
import styles from './Panels.module.css'

interface Props {
  ontology: Ontology
  intent: string
}

function constraintText(constraints: Record<string, unknown>): string {
  return Object.entries(constraints)
    .map(([k, v]) => `${k}: ${typeof v === 'string' ? v : JSON.stringify(v)}`)
    .join(', ')
}

/** Read-only view of an intent's slots. Props only, reused by the Config view. */
export function SlotPanel({ ontology, intent }: Props) {
  const slots = ontology.slots?.[intent] ?? []
  if (slots.length === 0) return <p className="muted">This intent has no slots.</p>

  return (
    <ul className={styles.list}>
      {slots.map((slot) => {
        const entities = slot.accepted_entities ?? []
        const labels = slot.accepted_labels ?? []
        const roles = slot.accepts_roles ?? []
        const constraints = slot.constraints && Object.keys(slot.constraints).length > 0 ? slot.constraints : null
        return (
          <li key={slot.name} className={styles.item}>
            <div className={styles.head}>
              <strong>{slot.name}</strong>
              {slot.required && <Badge tone="warning">required</Badge>}
            </div>
            {(entities.length > 0 || labels.length > 0) && (
              <div className={styles.chips}>
                {entities.map((e) => (
                  <span key={`e-${e}`} className={styles.chip}>
                    <span className={styles.dot} style={{ background: entityColor(ontology, e) }} />
                    {e}
                  </span>
                ))}
                {labels.map((l) => (
                  <span key={`l-${l}`} className={styles.chip}>
                    label: {l}
                  </span>
                ))}
              </div>
            )}
            {roles.length > 0 && <div className={styles.meta}>roles: {roles.join(', ')}</div>}
            {constraints && <div className={styles.meta}>constraints: {constraintText(constraints)}</div>}
          </li>
        )
      })}
    </ul>
  )
}
