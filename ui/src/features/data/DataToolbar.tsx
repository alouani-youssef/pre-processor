import { useEffect, useRef, useState, type RefObject } from 'react'
import type { DatasetFacets } from '../../api/types'
import { facetList } from './dataSelectors'
import { Pagination } from './Pagination'
import { PAGE_SIZES, type DataUrlState } from './useDataUrlState'
import styles from './DataView.module.css'

const SEARCH_DEBOUNCE_MS = 300

interface Props {
  state: DataUrlState
  facets: DatasetFacets | undefined
  total: number | undefined
  totalAll: number | undefined
  pageCount: number
  searchRef: RefObject<HTMLInputElement | null>
}

function FacetSelect({
  label,
  placeholder,
  value,
  counts,
  onChange,
}: {
  label: string
  placeholder: string
  value: string | null
  counts: Record<string, number> | undefined
  onChange: (value: string | null) => void
}) {
  const items = facetList([], counts, value)
  return (
    <select aria-label={label} value={value ?? ''} onChange={(e) => onChange(e.target.value || null)} disabled={items.length === 0 && !value}>
      <option value="">{placeholder}</option>
      {items.map(([name, n]) => (
        <option key={name} value={name}>{`${name} (${n})`}</option>
      ))}
    </select>
  )
}

/** Search, filters, result count, page size and pagination for the Data view. */
export function DataToolbar({ state, facets, total, totalAll, pageCount, searchRef }: Props) {
  const { q, set } = state
  const [draft, setDraft] = useState(q)

  // `set` changes identity on every URL change, so keep it out of the effect's deps.
  const setRef = useRef(set)
  setRef.current = set
  useEffect(() => setDraft(q), [q])
  useEffect(() => {
    // Blank input means "no search": nothing to commit when q is already empty.
    const next = draft.trim() === '' ? '' : draft
    if (next === q) return
    const timer = setTimeout(() => setRef.current({ q: next || null }), SEARCH_DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [draft, q])

  const filtered = Boolean(q || state.intent || state.entity || state.role || state.label || state.issues)
  const issues = facets?.issues

  return (
    <div className={styles.toolbar}>
      <div className={styles.toolbarRow}>
        <input
          ref={searchRef}
          type="search"
          className={styles.search}
          placeholder="Search text or id…  ( / )"
          aria-label="Search utterances"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <FacetSelect label="Entity filter" placeholder="Entity: any" value={state.entity} counts={facets?.entities} onChange={(v) => set({ entity: v })} />
        <FacetSelect label="Role filter" placeholder="Role: any" value={state.role} counts={facets?.roles} onChange={(v) => set({ role: v })} />
        <FacetSelect label="Label filter" placeholder="Label: any" value={state.label} counts={facets?.labels} onChange={(v) => set({ label: v })} />
        <select aria-label="Issues filter" value={state.issues ?? ''} onChange={(e) => set({ issues: e.target.value || null })}>
          <option value="">Issues: all</option>
          <option value="any">{`With issues (${issues?.any ?? 0})`}</option>
          <option value="error">{`Errors (${issues?.error ?? 0})`}</option>
          <option value="warning">{`Warnings (${issues?.warning ?? 0})`}</option>
        </select>
        <button
          type="button"
          className={styles.linkButton}
          disabled={!filtered}
          onClick={() => {
            setDraft('')
            set({ q: null, intent: null, entity: null, role: null, label: null, issues: null })
          }}
        >
          Clear filters
        </button>
      </div>
      <div className={styles.toolbarRow}>
        <span className={styles.resultCount} aria-live="polite">
          {total === undefined ? '…' : `${total} of ${totalAll}`}
        </span>
        {state.intent && <span className={styles.filterChip}>{`intent: ${state.intent}`}</span>}
        <span className={styles.spacer} />
        <label className={styles.sizeLabel}>
          Rows
          <select aria-label="Page size" value={state.size} onChange={(e) => set({ size: Number(e.target.value) })}>
            {PAGE_SIZES.map((n) => (
              <option key={n} value={n}>
                {n}
              </option>
            ))}
          </select>
        </label>
        <Pagination page={Math.min(state.page, pageCount)} pageCount={pageCount} onPage={(page) => set({ page })} />
      </div>
    </div>
  )
}
