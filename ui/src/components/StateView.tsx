import type { ReactNode } from 'react'

interface Props {
  loading?: boolean
  error?: Error | null
  empty?: boolean
  emptyMessage?: string
  children?: ReactNode
}

/** Renders loading / error / empty states, otherwise its children. */
export function StateView({ loading, error, empty, emptyMessage = 'Nothing here yet.', children }: Props) {
  if (loading) return <p className="state state-loading" role="status">Loading…</p>
  if (error) return <p className="state state-error" role="alert">{error.message}</p>
  if (empty) return <p className="state state-empty">{emptyMessage}</p>
  return <>{children}</>
}
