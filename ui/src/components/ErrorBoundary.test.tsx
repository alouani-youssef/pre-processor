import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import { ErrorBoundary } from './ErrorBoundary'

let shouldThrow = true
function Bomb() {
  if (shouldThrow) throw new Error('view exploded')
  return <p>view ok</p>
}

describe('ErrorBoundary', () => {
  beforeEach(() => vi.spyOn(console, 'error').mockImplementation(() => {}))
  afterEach(() => vi.restoreAllMocks())

  it('shows the error and recovers on reload', () => {
    shouldThrow = true
    render(
      <ErrorBoundary>
        <Bomb />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('alert')).toHaveTextContent('view exploded')
    shouldThrow = false
    fireEvent.click(screen.getByRole('button', { name: 'Reload view' }))
    expect(screen.getByText('view ok')).toBeInTheDocument()
  })

  it('resets on a new resetKey without remounting healthy children', () => {
    shouldThrow = true
    const { rerender } = render(
      <ErrorBoundary resetKey="/a">
        <Bomb />
      </ErrorBoundary>,
    )
    expect(screen.getByRole('alert')).toBeInTheDocument()
    shouldThrow = false
    rerender(
      <ErrorBoundary resetKey="/b">
        <Bomb />
      </ErrorBoundary>,
    )
    expect(screen.getByText('view ok')).toBeInTheDocument()

    let mounts = 0
    function Counter() {
      const [id] = useState(() => ++mounts)
      return <p>mount {id}</p>
    }
    const view = render(
      <ErrorBoundary resetKey="/models/v1">
        <Counter />
      </ErrorBoundary>,
    )
    view.rerender(
      <ErrorBoundary resetKey="/models/v2">
        <Counter />
      </ErrorBoundary>,
    )
    expect(screen.getByText('mount 1')).toBeInTheDocument()
    expect(mounts).toBe(1)
  })
})
