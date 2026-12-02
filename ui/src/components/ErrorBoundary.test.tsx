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
})
