import { render, screen, waitFor, within } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ConfigView } from './ConfigView'

const ontology = {
  name: 'demo',
  version: 3,
  languages: ['en'],
  thresholds: { language: 0.5, intent: 0.5, slot: 0.5 },
  intents: [{ name: 'reservation.create', description: 'Create a booking' }],
  entities: [
    { name: 'party_size', type: 'number', extractor_hint: 'number words', constraints: { min: 1 } },
    {
      name: 'room',
      type: 'enum',
      allowed_values: ['single', 'double'],
      aliases: { en: { dbl: 'double' } },
    },
  ],
  labels: [{ name: 'tone', allowed_values: ['polite', 'rude'], groups: { nice: ['polite'] } }],
  slots: { 'reservation.create': [{ name: 'size', accepted_entities: ['party_size'], required: true }] },
}
const detail = { name: 'demo', ontology_version: 3, revision: 'abcdef0123456789', ontology, datasets: {} }
const version = (over: object) => ({ model: 'demo:v1', version: 'v1', active: null, has_artifacts: true, has_evaluation: false, ...over })
const metrics = { model: 'demo:v1', evaluation: { recommended_thresholds: { language: 0.4, intent: 0.2, slot: 0.3 } } }

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

function renderView(versions: unknown[]) {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      if (url.includes('/versions')) return json({ versions })
      if (url.includes('/v1/metrics')) return json(metrics)
      return json(detail)
    }),
  )
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/demo/config']}>
        <Routes>
          <Route path="/:useCase/config" element={<ConfigView />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('ConfigView', () => {
  it('renders all sections, entity values and the footer', async () => {
    renderView([version({ active: true, has_evaluation: true })])
    for (const name of ['Thresholds', 'Intents', 'Entities', 'Labels', 'Slots']) {
      expect(await screen.findByRole('heading', { name, level: 2 })).toBeInTheDocument()
    }
    const row = screen.getByRole('row', { name: /room/ })
    expect(within(row).getByText('single')).toBeInTheDocument()
    expect(within(row).getByText('double')).toBeInTheDocument()
    expect(screen.getByText('min: 1')).toBeInTheDocument()
    expect(screen.getByText('aliases (en)')).toBeInTheDocument()
    expect(screen.getByText('groups')).toBeInTheDocument()
    expect(screen.getByText(/Ontology v3 · revision abcdef012345$/)).toBeInTheDocument()
  })

  it('shows the recommended intent threshold next to the configured one', async () => {
    renderView([version({ model: 'demo:v0', version: 'v0', has_evaluation: true }), version({ active: true, has_evaluation: true })])
    const row = await screen.findByRole('row', { name: /^intent/ })
    expect(await within(row).findByText('0.2')).toBeInTheDocument()
    expect(within(row).getByText('0.5')).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: /demo:v1/ })).toBeInTheDocument()
  })

  it('does not fetch metrics for an active version without artifacts or evaluation', async () => {
    renderView([version({ active: true, has_artifacts: false, has_evaluation: false })])
    const row = await screen.findByRole('row', { name: /^intent/ })
    expect(within(row).getByText('—')).toBeInTheDocument()
    const urls = () => (fetch as unknown as { mock: { calls: [string][] } }).mock.calls.map((c) => c[0])
    await waitFor(() => expect(urls().some((u) => u.includes('/versions'))).toBe(true))
    await new Promise((r) => setTimeout(r, 50))
    expect(urls().some((u) => u.includes('/v1/metrics'))).toBe(false)
  })

  it('shows a dash when no version is evaluated', async () => {
    renderView([version({})])
    const row = await screen.findByRole('row', { name: /^intent/ })
    expect(within(row).getByText('—')).toBeInTheDocument()
  })
})
