import { useState } from 'react'
import type { StudioIssue } from '../../api/types'
import styles from './DataView.module.css'

interface Props {
  fileIssues: StudioIssue[]
  totals: { error: number; warning: number }
}

/** Whole-file issue totals, and the issues tied to no served example. Independent of paging. */
export function FileIssues({ fileIssues, totals }: Props) {
  const [open, setOpen] = useState(true)
  if (fileIssues.length === 0 && totals.error + totals.warning === 0) return null
  return (
    <section aria-label="File issues" className={styles.fileIssues}>
      <div className={styles.fileIssuesHeader}>
        {fileIssues.length > 0 ? (
          <button type="button" aria-expanded={open} className={styles.linkButton} onClick={() => setOpen(!open)}>
            {`${open ? '▾' : '▸'} File issues (${fileIssues.length})`}
          </button>
        ) : (
          <span>Issues in this file</span>
        )}
        <span className={totals.error > 0 ? 'error-text' : 'muted'}>{`${totals.error} errors · ${totals.warning} warnings`}</span>
      </div>
      {open && fileIssues.length > 0 && (
        <ul>
          {fileIssues.map((i, n) => (
            <li key={n} className={i.severity === 'error' ? 'error-text' : undefined}>
              {`${i.severity}: ${i.message}`}
              {i.example_id ? ` (${i.example_id})` : ''}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
