import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { useDataUrlState } from './useDataUrlState'

function setup(search: string) {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <MemoryRouter initialEntries={[`/demo/data${search}`]}>{children}</MemoryRouter>
  )
  return renderHook(() => useDataUrlState(), { wrapper })
}

describe('useDataUrlState', () => {
  it('reads filters, page and size from the URL', () => {
    const { result } = setup('?lang=fr&split=eval&intent=a&entity=b&role=new&label=tone&issues=error&q=hi&page=3&size=100')
    expect(result.current).toMatchObject({
      lang: 'fr',
      split: 'eval',
      intent: 'a',
      entity: 'b',
      role: 'new',
      label: 'tone',
      issues: 'error',
      q: 'hi',
      page: 3,
      size: 100,
    })
  })

  it('falls back to defaults for invalid values', () => {
    const { result } = setup('?split=test&issues=1&page=0&size=7')
    expect(result.current).toMatchObject({ lang: null, split: 'train', issues: null, page: 1, size: 50, q: '' })
    expect(setup('?page=abc').result.current.page).toBe(1)
  })

  it('resets the page when a filter changes, but not when the page changes', () => {
    const { result } = setup('?page=4')
    act(() => result.current.set({ page: 5 }))
    expect(result.current.page).toBe(5)
    act(() => result.current.set({ intent: 'x' }))
    expect(result.current.intent).toBe('x')
    expect(result.current.page).toBe(1)
    act(() => result.current.set({ intent: null }))
    expect(result.current.intent).toBeNull()
  })
})
