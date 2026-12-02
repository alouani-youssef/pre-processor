import styles from './DataView.module.css'

interface Props {
  page: number
  pageCount: number
  onPage: (page: number) => void
}

const WINDOW = 2

/** Pages to show: first, last, and current ±2, with `null` for a gap. */
function pageItems(page: number, pageCount: number): (number | null)[] {
  const items: (number | null)[] = []
  for (let p = 1; p <= pageCount; p++) {
    if (p === 1 || p === pageCount || Math.abs(p - page) <= WINDOW) items.push(p)
    else if (items[items.length - 1] !== null) items.push(null)
  }
  return items
}

export function Pagination({ page, pageCount, onPage }: Props) {
  const nav = (label: string, text: string, target: number, disabled: boolean) => (
    <button type="button" aria-label={label} title={label} disabled={disabled} onClick={() => onPage(target)}>
      {text}
    </button>
  )
  return (
    <nav className={styles.pagination} aria-label="Pagination">
      {nav('First page', '«', 1, page <= 1)}
      {nav('Previous page', '‹', page - 1, page <= 1)}
      {pageItems(page, pageCount).map((p, i) =>
        p === null ? (
          <span key={`gap-${i}`} data-gap className={styles.gap}>
            …
          </span>
        ) : (
          <button
            key={p}
            type="button"
            data-page={p}
            aria-label={`Page ${p}`}
            aria-current={p === page ? 'page' : undefined}
            onClick={() => onPage(p)}
          >
            {p}
          </button>
        ),
      )}
      {nav('Next page', '›', page + 1, page >= pageCount)}
      {nav('Last page', '»', pageCount, page >= pageCount)}
    </nav>
  )
}
