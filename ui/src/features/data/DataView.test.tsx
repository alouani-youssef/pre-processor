import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { DataView } from './DataView'

const ontology = {
  name: 'demo',
  version: 1,
  languages: ['en', 'fr', 'ar'],
  thresholds: {},
  intents: [
    { name: 'reservation.create', description: 'Create' },
    { name: 'reservation.cancel', description: 'Cancel' },
  ],
  entities: [
    { name: 'party_size', type: 'number', extractor_hint: 'number words', constraints: { min: 1 }, allowed_values: [] },
    { name: 'booking_reference', type: 'string' },
  ],
  labels: [],
  slots: {
    'reservation.create': [
      { name: 'party_size', accepted_entities: ['party_size'], required: true },
    ],
    'reservation.cancel': [
      { name: 'booking_reference', accepted_entities: ['booking_reference'], required: false },
    ],
  },
}

const detail = {
  name: 'demo',
  ontology_version: 1,
  revision: 'r1',
  ontology,
  datasets: { en: { train: true, eval: true }, fr: { train: true, eval: false }, ar: { train: false, eval: false } },
}

const dataset = {
  use_case: 'demo',
  language: 'en',
  split: 'train',
  header: {},
  revision: 'r1',
  examples: [
    { id: 'e1', text: 'book for 3 people', intent: 'reservation.create', spans: [{ type: 'party_size', value: '3', start: 9, end: 10 }], labels: [] },
    { id: 'e2', text: 'book a table', intent: 'reservation.create', spans: [], labels: [] },
    { id: 'e3', text: 'cancel ABC123', intent: 'reservation.cancel', spans: [{ type: 'booking_reference', value: 'ABC123', start: 7, end: 13 }], labels: [] },
    { id: 'e4', text: 'cancel it 2 please', intent: 'reservation.cancel', spans: [{ type: 'party_size', value: '2', start: 10, end: 11 }], labels: [] },
  ],
  issues: [{ severity: 'error', code: 'span_text_mismatch', example_id: 'e2', message: 'bad span here' }],
}

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

function renderView(path = '/demo/data', det: unknown = detail, ds: unknown = dataset) {
  vi.stubGlobal('fetch', vi.fn((url: string) => (url.includes('/datasets/') ? json(ds) : json(det))))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/:useCase/data" element={<DataView />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('DataView', () => {
  it('lists issues not tied to a visible utterance as file issues', async () => {
    const ds = {
      ...dataset,
      issues: [
        { severity: 'error', code: 'header', example_id: null, message: 'missing header field' },
        { severity: 'warning', code: 'skipped', example_id: 'ghost', message: 'example skipped' },
        { severity: 'error', code: 'span_text_mismatch', example_id: 'e2', message: 'bad span here' },
      ],
    }
    renderView('/demo/data', detail, ds)
    const region = await screen.findByRole('region', { name: 'File issues' })
    expect(within(region).getByText(/missing header field/)).toBeInTheDocument()
    expect(within(region).getByText(/example skipped/)).toBeInTheDocument()
    expect(within(region).queryByText(/bad span here/)).not.toBeInTheDocument()
  })

  it('lists intents with counts and filters utterances on click', async () => {
    renderView()
    const create = await screen.findByRole('button', { name: /reservation\.create/ })
    await waitFor(() => expect(within(create).getByText('2')).toBeInTheDocument())
    expect(screen.getByText('book a table')).toBeInTheDocument()
    expect(screen.queryByText(/cancel ABC123/)).not.toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: /reservation\.cancel/ }))
    expect(await screen.findByText(/cancel it/)).toBeInTheDocument()
    expect(screen.queryByText('book a table')).not.toBeInTheDocument()
  })

  it('only offers languages whose split file exists', async () => {
    renderView()
    await screen.findByRole('button', { name: 'en' })
    expect(screen.getByRole('button', { name: 'fr' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'ar' })).not.toBeInTheDocument()
  })

  it('groups utterances by intent for a selected entity', async () => {
    renderView()
    await userEvent.click(await screen.findByRole('tab', { name: 'Entities' }))
    await userEvent.click(await screen.findByRole('button', { name: /party_size/ }))
    const headings = await screen.findAllByRole('heading', { level: 3 })
    expect(headings.map((h) => h.textContent)).toEqual(['reservation.create', 'reservation.cancel'])
    expect(screen.getByText('number words')).toBeInTheDocument()
  })

  it('shows only flagged utterances when the issues toggle is on', async () => {
    renderView()
    expect(await screen.findByText('1 errors · 0 warnings')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: /only with issues/i }))
    await waitFor(() => expect(screen.queryByText(/book for/)).not.toBeInTheDocument())
    expect(screen.getByText('book a table')).toBeInTheDocument()
    expect(screen.getByLabelText('bad span here')).toBeInTheDocument()
  })

  it('shows the slot panel with required badge', async () => {
    renderView()
    const panel = await screen.findByRole('complementary', { name: 'Slots' })
    expect(within(panel).getByText('required')).toBeInTheDocument()
    expect(within(panel).getByText('party_size', { selector: 'strong' })).toBeInTheDocument()
  })

  it('shows the below-target hint', async () => {
    renderView()
    expect(await screen.findByText('Add 38 more utterances to reach the train target.')).toBeInTheDocument()
  })

  it('shows the empty state without fetching when no language has the split', async () => {
    const noEval = { ...detail, datasets: { en: { train: true, eval: false } } }
    renderView('/demo/data?split=eval', noEval)
    expect(await screen.findByText(/No eval data/)).toBeInTheDocument()
    const urls = (fetch as unknown as { mock: { calls: string[][] } }).mock.calls.map((c) => c[0])
    expect(urls.some((u) => u.includes('/datasets/'))).toBe(false)
  })
})
