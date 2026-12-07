import { useState } from 'react'
import { count, pct } from './format'

export interface MetricColumn {
  key: string
  header: string
  format: (v: unknown) => string
}

export const CLASS_COLUMNS: MetricColumn[] = [
  { key: 'precision', header: 'Precision', format: pct },
  { key: 'recall', header: 'Recall', format: pct },
  { key: 'f1', header: 'F1', format: pct },
  { key: 'support', header: 'Support', format: count },
]

export const VALUE_COLUMNS: MetricColumn[] = [
  { key: 'correct', header: 'Correct', format: count },
  { key: 'wrong', header: 'Wrong', format: count },
  { key: 'not_filled', header: 'Not filled', format: count },
  { key: 'total', header: 'Total', format: count },
]

const LOW_F1 = 0.5

type Row = Record<string, unknown>

export function MetricTable({
  label,
  rows,
  columns = CLASS_COLUMNS,
}: {
  label: string
  rows: Record<string, object> | undefined
  columns?: MetricColumn[]
}) {
  const [sort, setSort] = useState<{ key: string; dir: 'asc' | 'desc' } | null>(null)
  const [filter, setFilter] = useState('')
  const all = Object.entries((rows ?? {}) as Record<string, Row>)
  const q = filter.trim().toLowerCase()
  const entries = all.filter(([name]) => name.toLowerCase().includes(q))
  const num = (row: Row, key: string) => (typeof row[key] === 'number' ? (row[key] as number) : null)

  if (sort) {
    const sign = sort.dir === 'asc' ? 1 : -1
    entries.sort(([an, a], [bn, b]) => {
      if (sort.key === '') return sign * an.localeCompare(bn)
      const x = num(a, sort.key)
      const y = num(b, sort.key)
      if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1
      return sign * (x - y)
    })
  }

  const toggle = (key: string) =>
    setSort((s) => (s?.key === key ? { key, dir: s.dir === 'desc' ? 'asc' : 'desc' } : { key, dir: key === '' ? 'asc' : 'desc' }))
  const head = (key: string, title: string) => (
    <th key={key} aria-sort={sort?.key === key ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}>
      <button type="button" className="sort-button" onClick={() => toggle(key)}>
        {title}
        {sort?.key === key ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ''}
      </button>
    </th>
  )

  if (all.length === 0) return <p className="muted">No data</p>
  return (
    <div className="metric-table">
      <input
        type="search"
        className="table-filter"
        placeholder={`Filter ${label.toLowerCase()}…`}
        aria-label="Filter rows"
        value={filter}
        onChange={(e) => setFilter(e.target.value)}
      />
      {entries.length === 0 ? (
        <p className="muted">No row matches.</p>
      ) : (
        <table className="table">
          <thead>
            <tr>
              {head('', label)}
              {columns.map((c) => head(c.key, c.header))}
            </tr>
          </thead>
          <tbody>
            {entries.map(([name, row]) => {
              const f1 = num(row, 'f1')
              const low = f1 !== null && f1 < LOW_F1
              return (
                <tr key={name} data-low={low ? 'true' : undefined} className={low ? 'row-low' : undefined}>
                  <td>{name}</td>
                  {columns.map((c) => (
                    <td key={c.key}>{c.format(row[c.key])}</td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </div>
  )
}
