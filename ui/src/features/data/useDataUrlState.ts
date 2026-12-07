import { useCallback, useMemo } from 'react'
import { useSearchParams } from 'react-router-dom'

export type Split = 'train' | 'eval'
export type IssueFilter = 'any' | 'error' | 'warning'

export const PAGE_SIZES = [25, 50, 100, 200] as const
export const DEFAULT_SIZE = 50
const ISSUE_FILTERS: IssueFilter[] = ['any', 'error', 'warning']

export interface DataUrlState {
  /** As written in the URL; the view resolves it against the available languages. */
  lang: string | null
  split: Split
  q: string
  intent: string | null
  entity: string | null
  role: string | null
  label: string | null
  issues: IssueFilter | null
  page: number
  size: number
  /** Apply changes (`null` removes a key). Any change other than `page` resets to page 1. */
  set: (changes: Partial<Record<'lang' | 'split' | 'q' | 'intent' | 'entity' | 'role' | 'label' | 'issues' | 'page' | 'size', string | number | null>>) => void
}

/** Data-view state kept in the URL: `?lang&split&intent&entity&role&label&issues&q&page&size`. */
export function useDataUrlState(): DataUrlState {
  const [params, setParams] = useSearchParams()

  const set = useCallback<DataUrlState['set']>(
    (changes) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          for (const [k, v] of Object.entries(changes)) {
            if (v === null || v === undefined || v === '') next.delete(k)
            else next.set(k, String(v))
          }
          if (Object.keys(changes).some((k) => k !== 'page')) next.delete('page')
          if (next.get('page') === '1') next.delete('page')
          if (next.get('size') === String(DEFAULT_SIZE)) next.delete('size')
          return next
        },
        { replace: true },
      )
    },
    [setParams],
  )

  return useMemo(() => {
    const get = (k: string) => params.get(k) || null
    const page = Number.parseInt(params.get('page') ?? '', 10)
    const size = Number(params.get('size'))
    const issues = params.get('issues') as IssueFilter | null
    return {
      lang: get('lang'),
      split: params.get('split') === 'eval' ? 'eval' : 'train',
      q: params.get('q') ?? '',
      intent: get('intent'),
      entity: get('entity'),
      role: get('role'),
      label: get('label'),
      issues: issues && ISSUE_FILTERS.includes(issues) ? issues : null,
      page: Number.isFinite(page) && page >= 1 ? page : 1,
      size: (PAGE_SIZES as readonly number[]).includes(size) ? size : DEFAULT_SIZE,
      set,
    }
  }, [params, set])
}
