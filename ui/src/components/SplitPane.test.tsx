import { fireEvent, render, screen } from '@testing-library/react'
import { SplitPane } from './SplitPane'

function renderPane() {
  return render(
    <SplitPane id="t" left={<p>left content</p>} right={<p>right content</p>}>
      <p>center content</p>
    </SplitPane>,
  )
}

beforeEach(() => localStorage.clear())

describe('SplitPane', () => {
  it('renders left, center and right', () => {
    renderPane()
    for (const text of ['left content', 'center content', 'right content']) {
      expect(screen.getByText(text)).toBeInTheDocument()
    }
  })

  it('collapses the left panel and remembers it', () => {
    const { unmount } = renderPane()
    fireEvent.click(screen.getByRole('button', { name: 'Collapse left panel' }))
    expect(screen.queryByText('left content')).not.toBeInTheDocument()
    expect(JSON.parse(localStorage.getItem('studio.split.t')!).leftCollapsed).toBe(true)
    unmount()
    renderPane()
    expect(screen.queryByText('left content')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Expand left panel' }))
    expect(screen.getByText('left content')).toBeInTheDocument()
  })

  it('resizes with the keyboard and restores the width on remount', () => {
    const { unmount } = renderPane()
    const [leftHandle] = screen.getAllByRole('separator')
    expect(leftHandle).toHaveAttribute('aria-valuenow', '280')
    fireEvent.keyDown(leftHandle, { key: 'ArrowRight' })
    expect(leftHandle).toHaveAttribute('aria-valuenow', '296')
    unmount()
    renderPane()
    expect(screen.getAllByRole('separator')[0]).toHaveAttribute('aria-valuenow', '296')
  })

  it('never shrinks a panel below the minimum', () => {
    renderPane()
    const [leftHandle] = screen.getAllByRole('separator')
    for (let i = 0; i < 20; i++) fireEvent.keyDown(leftHandle, { key: 'ArrowLeft' })
    expect(leftHandle).toHaveAttribute('aria-valuenow', '180')
  })

  it('ignores a corrupt stored value', () => {
    localStorage.setItem('studio.split.t', '{not json')
    renderPane()
    expect(screen.getAllByRole('separator')[0]).toHaveAttribute('aria-valuenow', '280')
  })
})
