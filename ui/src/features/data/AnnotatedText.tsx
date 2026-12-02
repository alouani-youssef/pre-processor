import type { ReactNode } from 'react'
import type { StudioLabel, StudioSpan } from '../../api/types'
import { segment, spanEndsAt, type Range } from '../../model/annotations'
import styles from './AnnotatedText.module.css'

interface Props {
  text: string
  spans: StudioSpan[]
  labels: StudioLabel[]
  colorOf: (type: string) => string
  /** Code-point ranges to highlight as search matches. */
  marks?: Range[]
  /** Editor hook; not used yet. */
  onSelectRange?: (start: number, end: number) => void
}

function spanTitle(s: StudioSpan): string {
  const parts = [`type: ${s.type}`, `value: ${s.value}`]
  if (s.normalized !== undefined && s.normalized !== null) {
    parts.push(`normalized: ${typeof s.normalized === 'string' ? s.normalized : JSON.stringify(s.normalized)}`)
  }
  if (s.role) parts.push(`role: ${s.role}`)
  return parts.join('\n')
}

export function AnnotatedText({ text, spans, labels, colorOf, marks }: Props) {
  const segments = segment(text, spans, marks)

  return (
    <div>
      <div className={styles.text}>
        {segments.map((seg) => {
          const tags = spanEndsAt(seg).map((s, i) => (
            <span
              key={`tag-${i}-${s.type}-${s.start}`}
              className={styles.tag}
              style={{ background: colorOf(s.type) }}
              title={spanTitle(s)}
            >
              {s.type}
            </span>
          ))
          const content: ReactNode = seg.marked ? <mark className={styles.mark}>{seg.text}</mark> : seg.text
          let body: ReactNode = content
          if (seg.spans.length > 0 && !seg.grouped) {
            const s = seg.spans[0]
            body = (
              <span
                data-kind="highlight"
                className={styles.highlight}
                style={{ background: `color-mix(in srgb, ${colorOf(s.type)} 30%, transparent)` }}
                title={spanTitle(s)}
              >
                {content}
              </span>
            )
          } else if (seg.grouped) {
            for (let i = seg.spans.length - 1; i >= 0; i--) {
              const s = seg.spans[i]
              body = (
                <span
                  data-kind="underline"
                  className={styles.underline}
                  style={{ borderBottom: `2px solid ${colorOf(s.type)}`, paddingBottom: 1 + seg.depths[i] * 3 }}
                  title={spanTitle(s)}
                >
                  {body}
                </span>
              )
            }
          }
          return (
            <span key={`${seg.start}-${seg.end}`}>
              {body}
              {tags}
            </span>
          )
        })}
      </div>
      {labels.length > 0 && (
        <div className={styles.labels}>
          {labels.map((l, i) => (
            <span key={`${l.type}-${l.value}-${i}`} className={styles.chip}>
              {`${l.type}: ${l.value}`}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}
