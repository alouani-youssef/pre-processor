import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MetricTable } from './MetricTable'

const rows = {
  alpha: { precision: 0.9, recall: 0.8, f1: 0.85, support: 10 },
  beta: { precision: 0.4, recall: 0.25, f1: 0.31, support: 5 },
  gamma: { precision: 1, recall: 1, support: 7 },
}

const names = () => screen.getAllByRole('row').slice(1).map((r) => within(r).getAllByRole('cell')[0].textContent)

describe('MetricTable', () => {
  it('renders rows from the metrics map', () => {
    render(<MetricTable label="Intent" rows={rows} />)
    expect(screen.getByText('alpha')).toBeInTheDocument()
    expect(screen.getByText('85.0%')).toBeInTheDocument()
    expect(screen.getByText('10')).toBeInTheDocument()
  })

  it('sorts by a column when its header is clicked', async () => {
    render(<MetricTable label="Intent" rows={rows} />)
    await userEvent.click(screen.getByRole('button', { name: /^F1/ }))
    expect(names()).toEqual(['alpha', 'beta', 'gamma'])
    await userEvent.click(screen.getByRole('button', { name: /^F1/ }))
    expect(names()).toEqual(['beta', 'alpha', 'gamma'])
  })

  it('highlights rows with F1 below 0.5', () => {
    render(<MetricTable label="Intent" rows={rows} />)
    expect(screen.getByText('beta').closest('tr')).toHaveAttribute('data-low', 'true')
    expect(screen.getByText('alpha').closest('tr')).not.toHaveAttribute('data-low')
  })

  it('shows a dash for a missing column', () => {
    render(<MetricTable label="Intent" rows={rows} />)
    const cells = within(screen.getByText('gamma').closest('tr')!).getAllByRole('cell')
    expect(cells[3].textContent).toBe('—')
    expect(screen.getByText('gamma').closest('tr')).not.toHaveAttribute('data-low')
  })

  it('filters rows by name', async () => {
    render(<MetricTable label="Intent" rows={rows} />)
    await userEvent.type(screen.getByRole('searchbox', { name: 'Filter rows' }), 'ALP')
    expect(names()).toEqual(['alpha'])
    await userEvent.clear(screen.getByRole('searchbox', { name: 'Filter rows' }))
    await userEvent.type(screen.getByRole('searchbox', { name: 'Filter rows' }), 'zzz')
    expect(screen.getByText('No row matches.')).toBeInTheDocument()
  })
})
