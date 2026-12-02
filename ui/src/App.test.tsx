import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { App } from './App'

const ontology = {
  name: 'reservation_management',
  version: 4,
  languages: ['en'],
  thresholds: { language: 0.5, intent: 0.5, slot: 0.5 },
  intents: [{ name: 'reservation.create', description: 'Create' }],
  entities: [],
  labels: [],
  slots: {},
}
const detail = { name: 'reservation_management', ontology_version: 4, revision: 'abc', ontology, datasets: {} }
const useCases = {
  use_cases: [
    { name: 'reservation_management', valid: true, languages: ['en'], datasets: {}, trainable_languages: [], models: [] },
    { name: 'complaint_management', valid: true, languages: ['en'], datasets: {}, trainable_languages: [], models: [] },
    { name: 'broken', valid: false, languages: [], datasets: {}, trainable_languages: [], models: [] },
  ],
}
const versions = {
  use_case: 'reservation_management',
  versions: [{ model: 'reservation_management:v1.0.0', version: 'v1.0.0', status: 'succeeded', active: true, has_artifacts: true, has_evaluation: false }],
}

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

function Where() {
  return <output data-testid="path">{useLocation().pathname}</output>
}

function renderAt(path: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      if (url.endsWith('/v1/use-cases')) return json(useCases)
      if (url.includes('/versions')) return json(versions)
      return json(detail)
    }),
  )
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('App shell', () => {
  it('lazy-loads the config view', async () => {
    renderAt('/reservation_management/config')
    expect(await screen.findByRole('heading', { name: 'Thresholds', level: 2 })).toBeInTheDocument()
  })

  it('switches use case and keeps the current tab', async () => {
    renderAt('/reservation_management/config')
    const switcher = await screen.findByRole('combobox', { name: 'Use case' })
    await screen.findByRole('option', { name: 'complaint_management' })
    expect(screen.queryByRole('option', { name: 'broken' })).not.toBeInTheDocument()
    await userEvent.selectOptions(switcher, 'complaint_management')
    expect(screen.getByTestId('path')).toHaveTextContent('/complaint_management/config')
  })

  it('shows the active model in the top bar', async () => {
    renderAt('/reservation_management/config')
    const bar = await screen.findByRole('banner')
    expect(await within(bar).findByText('v1.0.0')).toBeInTheDocument()
    expect(within(bar).getByText('active')).toBeInTheDocument()
  })

  it('provides the toolbar slot', async () => {
    const { container } = renderAt('/reservation_management/config')
    await screen.findByRole('combobox', { name: 'Use case' })
    expect(container.querySelector('#shell-toolbar')).not.toBeNull()
  })
})
