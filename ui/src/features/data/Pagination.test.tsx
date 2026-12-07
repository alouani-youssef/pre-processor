import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Pagination } from './Pagination'

describe('Pagination', () => {
  it('shows a window around the current page with ellipses', async () => {
    const onPage = vi.fn()
    render(<Pagination page={10} pageCount={20} onPage={onPage} />)
    const nav = screen.getByRole('navigation', { name: 'Pagination' })
    const labels = Array.from(nav.querySelectorAll('[data-page], [data-gap]')).map((el) => el.textContent)
    expect(labels).toEqual(['1', '…', '8', '9', '10', '11', '12', '…', '20'])
    expect(screen.getByRole('button', { name: 'Page 10' })).toHaveAttribute('aria-current', 'page')
    await userEvent.click(screen.getByRole('button', { name: 'Next page' }))
    expect(onPage).toHaveBeenCalledWith(11)
    await userEvent.click(screen.getByRole('button', { name: 'Last page' }))
    expect(onPage).toHaveBeenCalledWith(20)
  })

  it('disables previous on the first page and next on the last', () => {
    render(<Pagination page={1} pageCount={1} onPage={() => {}} />)
    expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()
  })
})
