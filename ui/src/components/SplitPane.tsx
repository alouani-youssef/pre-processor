import { useCallback, useEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react'
import styles from './SplitPane.module.css'

type Side = 'left' | 'right'

interface Layout {
  left: number
  right: number
  leftCollapsed: boolean
  rightCollapsed: boolean
}

interface Props {
  /** Storage key suffix: sizes persist under `studio.split.<id>`. */
  id: string
  left?: ReactNode
  right?: ReactNode
  defaultLeft?: number
  defaultRight?: number
  min?: number
  children: ReactNode
}

const STEP = 16
const MAX = 720

function readLayout(key: string, fallback: Layout): Layout {
  try {
    const raw = localStorage.getItem(key)
    if (!raw) return fallback
    const stored = JSON.parse(raw) as Partial<Layout>
    return {
      left: typeof stored.left === 'number' ? stored.left : fallback.left,
      right: typeof stored.right === 'number' ? stored.right : fallback.right,
      leftCollapsed: stored.leftCollapsed === true,
      rightCollapsed: stored.rightCollapsed === true,
    }
  } catch {
    return fallback
  }
}

/** Left / centre / right panels filling the parent; side panels resize and collapse. */
export function SplitPane({ id, left, right, defaultLeft = 280, defaultRight = 320, min = 180, children }: Props) {
  const key = `studio.split.${id}`
  const [layout, setLayout] = useState<Layout>(() =>
    readLayout(key, { left: defaultLeft, right: defaultRight, leftCollapsed: false, rightCollapsed: false }),
  )
  const drag = useRef<{ side: Side; startX: number; startWidth: number } | null>(null)

  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(layout))
    } catch {
      /* storage full or disabled: sizes just don't persist */
    }
  }, [key, layout])

  const clamp = useCallback((w: number) => Math.min(MAX, Math.max(min, Math.round(w))), [min])
  const resize = (side: Side, width: number) => setLayout((l) => ({ ...l, [side]: clamp(width) }))
  const toggle = (side: Side) =>
    setLayout((l) => (side === 'left' ? { ...l, leftCollapsed: !l.leftCollapsed } : { ...l, rightCollapsed: !l.rightCollapsed }))

  const onPointerDown = (side: Side) => (e: PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button')) return
    drag.current = { side, startX: e.clientX, startWidth: layout[side] }
    e.currentTarget.setPointerCapture?.(e.pointerId)
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d) return
    const delta = e.clientX - d.startX
    resize(d.side, d.side === 'left' ? d.startWidth + delta : d.startWidth - delta)
  }
  const onPointerUp = () => {
    drag.current = null
  }
  const onKeyDown = (side: Side) => (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
    e.preventDefault()
    const grow = (e.key === 'ArrowRight') === (side === 'left')
    resize(side, layout[side] + (grow ? STEP : -STEP))
  }

  const handle = (side: Side, collapsed: boolean) => {
    const label = `${collapsed ? 'Expand' : 'Collapse'} ${side} panel`
    const arrow = (side === 'left') === collapsed ? '›' : '‹'
    return (
      <div
        className={styles.handle}
        role="separator"
        aria-orientation="vertical"
        aria-label={`Resize ${side} panel`}
        aria-valuenow={layout[side]}
        aria-valuemin={min}
        aria-valuemax={MAX}
        tabIndex={collapsed ? -1 : 0}
        onPointerDown={collapsed ? undefined : onPointerDown(side)}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onKeyDown={collapsed ? undefined : onKeyDown(side)}
      >
        <button type="button" className={styles.toggle} aria-label={label} title={label} onClick={() => toggle(side)}>
          {arrow}
        </button>
      </div>
    )
  }

  return (
    <div className={styles.split}>
      {left !== undefined && (
        <>
          {!layout.leftCollapsed && (
            <aside className={styles.panel} style={{ width: layout.left }}>
              {left}
            </aside>
          )}
          {handle('left', layout.leftCollapsed)}
        </>
      )}
      <section className={`${styles.panel} ${styles.center}`}>{children}</section>
      {right !== undefined && (
        <>
          {handle('right', layout.rightCollapsed)}
          {!layout.rightCollapsed && (
            <aside className={styles.panel} style={{ width: layout.right }}>
              {right}
            </aside>
          )}
        </>
      )}
    </div>
  )
}
