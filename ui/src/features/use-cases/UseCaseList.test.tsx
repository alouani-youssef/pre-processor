import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { UseCaseList } from './UseCaseList'

const useCases = {
  use_cases: [
    {
      name: 'reservation_management',
      valid: true,
      ontology_version: 4,
      languages: ['en', 'fr'],
      datasets: { en: { train: true, eval: true }, fr: { train: true, eval: false } },
      trainable_languages: ['en', 'fr'],
      models: ['reservation_management:v1.0.0', 'reservation_management:v1.1.0'],
    },
    {
      name: 'support',
      valid: true,
      ontology_version: 1,
      languages: ['en'],
      datasets: { en: { train: true, eval: true } },
      trainable_languages: ['en'],
      models: [],
    },
    {
      name: 'broken',
      valid: false,
      error: 'invalid_ontology',
      error_message: 'intent x is duplicated',
      languages: [],
      datasets: {},
      trainable_languages: [],
      models: [],
    },
  ],
}
const models = {
  models: [
    { model: 'reservation_management:v1.0.0', use_case: 'reservation_management', version: 'v1.0.0', active: false, loaded: true },
    { model: 'reservation_management:v1.1.0', use_case: 'reservation_management', version: 'v1.1.0', active: true, loaded: true },
  ],
}

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
}

function renderList() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <UseCaseList />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('UseCaseList', () => {
  it('renders valid use cases as links with details and the active model', async () => {
    vi.stubGlobal('fetch', (url: string) =>
      url.includes('/v1/models') ? json(models) : json(useCases),
    )
    renderList()
    const link = await screen.findByRole('link', { name: /reservation_management/ })
    expect(link).toHaveAttribute('href', '/reservation_management/data')
    expect(screen.getByRole('link', { name: /support/ })).toHaveAttribute('href', '/support/data')
    expect(screen.getByText('v4')).toBeInTheDocument()
    expect(screen.getAllByText('fr').length).toBeGreaterThan(0)
    expect(screen.getByText('v1.0.0')).toBeInTheDocument()
    expect(await screen.findByText('active')).toBeInTheDocument()
    expect(screen.getByLabelText('reservation_management fr eval missing')).toBeInTheDocument()
  })

  it('omits the active badge when models answers 503', async () => {
    vi.stubGlobal('fetch', (url: string) =>
      url.includes('/v1/models') ? json({ detail: 'no store' }, 503) : json(useCases),
    )
    renderList()
    await screen.findByRole('link', { name: /reservation_management/ })
    expect(screen.getByText('v1.1.0')).toBeInTheDocument()
    expect(screen.queryByText('active')).not.toBeInTheDocument()
  })

  it('renders an invalid entry with its message and no link', async () => {
    vi.stubGlobal('fetch', (url: string) =>
      url.includes('/v1/models') ? json(models) : json(useCases),
    )
    renderList()
    expect(await screen.findByText('intent x is duplicated')).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: /broken/ })).not.toBeInTheDocument()
  })

  it('renders the error state when the fetch fails', async () => {
    vi.stubGlobal('fetch', () => json({ detail: 'boom' }, 500))
    renderList()
    expect(await screen.findByRole('alert')).toHaveTextContent('boom')
  })
})
