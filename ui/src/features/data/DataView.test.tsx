import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { StudioIssue, StudioPageExample } from '../../api/types'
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
    'reservation.create': [{ name: 'party_size', accepted_entities: ['party_size'], required: true }],
    'reservation.cancel': [{ name: 'booking_reference', accepted_entities: ['booking_reference'], required: false }],
  },
}

const detail = {
  name: 'demo',
  ontology_version: 1,
  revision: 'r1',
  ontology,
  datasets: { en: { train: true, eval: true }, fr: { train: true, eval: false }, ar: { train: false, eval: false } },
}

/** 120 examples: odd ids create a booking for N people (a party_size span when N ends in 3),
 *  even ids cancel a reference. Row text is plain elsewhere so it can be found whole. */
const EXAMPLES: StudioPageExample[] = Array.from({ length: 120 }, (_, i) => {
  const n = i + 1
  const issues: StudioIssue[] =
    n === 2 ? [{ severity: 'error', code: 'span_text_mismatch', example_id: 'e2', message: 'bad span here' }] : []
  if (n % 2 === 1) {
    const text = `book for ${n} people`
    const spans = n % 10 === 3 ? [{ type: 'party_size', value: String(n), start: 9, end: 9 + String(n).length }] : []
    return { id: `e${n}`, text, intent: 'reservation.create', spans, labels: [], issues }
  }
  return { id: `e${n}`, text: `cancel REF${n}`, intent: 'reservation.cancel', spans: [], labels: [], issues }
})

const FILE_ISSUES: StudioIssue[] = [{ severity: 'warning', code: 'header', example_id: null, message: 'missing header field' }]

type Filters = Record<'q' | 'intent' | 'entity' | 'issues', string | null>

function matches(ex: StudioPageExample, f: Filters, skip?: keyof Filters) {
  if (skip !== 'q' && f.q && !ex.text.toLowerCase().includes(f.q.toLowerCase()) && !ex.id.includes(f.q)) return false
  if (skip !== 'intent' && f.intent && ex.intent !== f.intent) return false
  if (skip !== 'entity' && f.entity && !ex.spans.some((s) => s.type === f.entity)) return false
  if (skip !== 'issues' && f.issues && ex.issues.length === 0) return false
  return true
}

function count(f: Filters, skip: keyof Filters, keys: (ex: StudioPageExample) => string[]) {
  const out: Record<string, number> = {}
  for (const ex of EXAMPLES.filter((e) => matches(e, f, skip))) for (const k of new Set(keys(ex))) out[k] = (out[k] ?? 0) + 1
  return out
}

/** A small stand-in for the paged dataset endpoint. */
function fakeDataset(url: string) {
  const p = new URL(url, 'http://x').searchParams
  const f: Filters = { q: p.get('q'), intent: p.get('intent'), entity: p.get('entity'), issues: p.get('issues') }
  const offset = Number(p.get('offset') ?? 0)
  const limit = Number(p.get('limit') ?? 50)
  const matching = EXAMPLES.filter((e) => matches(e, f))
  const withIssues = EXAMPLES.filter((e) => matches(e, f, 'issues') && e.issues.length > 0).length
  return {
    use_case: 'demo',
    language: 'en',
    split: 'train',
    header: {},
    revision: 'r1',
    examples: matching.slice(offset, offset + limit),
    total: matching.length,
    total_all: EXAMPLES.length,
    offset,
    limit,
    facets: {
      intents: count(f, 'intent', (e) => [e.intent]),
      entities: count(f, 'entity', (e) => e.spans.map((s) => s.type)),
      roles: {},
      labels: {},
      issues: { any: withIssues, error: withIssues, warning: 0 },
    },
    issue_totals: { error: 1, warning: 1 },
    file_issues: FILE_ISSUES,
  }
}

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

function Where() {
  const { search } = useLocation()
  return <output data-testid="search">{search}</output>
}

type Responder = (url: string) => Promise<Response> | undefined

function renderView(path = '/demo/data', det: unknown = detail, respond?: Responder) {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      if (url.includes('/datasets/')) return respond?.(url) ?? json(fakeDataset(url))
      return json(det)
    }),
  )
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/:useCase/data" element={<DataView />} />
        </Routes>
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/** Query params of every dataset request made so far. */
function datasetRequests(): URLSearchParams[] {
  const calls = (fetch as unknown as { mock: { calls: string[][] } }).mock.calls
  return calls.map((c) => c[0]).filter((u) => u.includes('/datasets/')).map((u) => new URL(u, 'http://x').searchParams)
}

beforeEach(() => localStorage.clear())
afterEach(() => vi.unstubAllGlobals())

describe('DataView', () => {
  it('requests the first page and shows the counts', async () => {
    renderView()
    expect(await screen.findByText('book for 1 people')).toBeInTheDocument()
    const [first] = datasetRequests()
    expect(first.get('offset')).toBe('0')
    expect(first.get('limit')).toBe('50')
    expect(screen.getByText('120 of 120')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem', { name: /^Utterance/ })).toHaveLength(50)
  })

  it('filters by intent on the server and clears on a second click', async () => {
    renderView()
    const create = await screen.findByRole('button', { name: /reservation\.create/ })
    await waitFor(() => expect(within(create).getByText('60')).toBeInTheDocument())
    await userEvent.click(create)
    await waitFor(() => expect(screen.queryByText('cancel REF2')).not.toBeInTheDocument())
    expect(datasetRequests().some((p) => p.get('intent') === 'reservation.create' && p.get('offset') === '0')).toBe(true)
    expect(screen.getByText('60 of 120')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /reservation\.create/ }))
    expect(await screen.findByText('cancel REF2')).toBeInTheDocument()
  })

  it('debounces the search and highlights matches', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search utterances' }), 'REF1')
    expect(datasetRequests().some((p) => p.get('q') !== null)).toBe(false)
    await waitFor(() => expect(datasetRequests().at(-1)!.get('q')).toBe('REF1'))
    expect(datasetRequests().filter((p) => p.get('q') !== null).map((p) => p.get('q'))).toEqual(['REF1'])
    expect(await screen.findByTestId('search')).toHaveTextContent('q=REF1')
    const marks = await screen.findAllByText('REF1', { selector: 'mark' })
    expect(marks.length).toBeGreaterThan(0)
  })

  it('moves pages with ] and [ and numbers rows globally', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    fireEvent.keyDown(document.body, { key: ']' })
    expect(await screen.findByText('book for 51 people')).toBeInTheDocument()
    expect(screen.getByTestId('search')).toHaveTextContent('page=2')
    const row = screen.getByRole('listitem', { name: 'Utterance e51' })
    expect(within(row).getByText('51')).toBeInTheDocument()
    fireEvent.keyDown(document.body, { key: '[' })
    expect(await screen.findByText('book for 1 people')).toBeInTheDocument()
  })

  it('shortcuts ignored while typing', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    const search = screen.getByRole('searchbox', { name: 'Search utterances' })
    await userEvent.type(search, '[[]/')
    expect(search).toHaveValue('[]/')
    expect(search).toHaveFocus()
    expect(screen.getByTestId('search')).not.toHaveTextContent('page=')
    expect(screen.getByText('book for 1 people')).toBeInTheDocument()
  })

  it('focuses the search with /', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    fireEvent.keyDown(document.body, { key: '/' })
    expect(screen.getByRole('searchbox', { name: 'Search utterances' })).toHaveFocus()
  })

  it('stale filter value and out-of-range page', async () => {
    const stale = (url: string) => {
      const body = fakeDataset(url.replace('intent=gone', ''))
      return json({ ...body, examples: [], total: 120, facets: { ...body.facets, intents: { 'reservation.create': 60 } } })
    }
    renderView('/demo/data?intent=gone&page=99', detail, stale)
    const gone = await screen.findByRole('button', { name: /gone/ })
    expect(within(gone).getByText('0')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('page=3'))
    await waitFor(() => expect(datasetRequests().at(-1)!.get('offset')).toBe('100'))
  })

  it('keeps file issues visible on every page', async () => {
    renderView()
    const region = await screen.findByRole('region', { name: 'File issues' })
    expect(within(region).getByText(/missing header field/)).toBeInTheDocument()
    expect(within(region).getByText('1 errors · 1 warnings')).toBeInTheDocument()
    fireEvent.keyDown(document.body, { key: ']' })
    await screen.findByText('book for 51 people')
    expect(within(screen.getByRole('region', { name: 'File issues' })).getByText(/missing header field/)).toBeInTheDocument()
  })

  it('keeps the previous rows while the next page loads', async () => {
    renderView('/demo/data', detail, (url) => (url.includes('offset=50') ? new Promise<Response>(() => {}) : undefined))
    await screen.findByText('book for 1 people')
    fireEvent.keyDown(document.body, { key: ']' })
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent('page=2'))
    expect(screen.getByText('book for 1 people')).toBeInTheDocument()
  })

  it('marks rows with issues and filters by issues', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    expect(screen.getByLabelText('bad span here')).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Issues filter' }), 'error')
    await waitFor(() => expect(datasetRequests().at(-1)!.get('issues')).toBe('error'))
    expect(await screen.findByText('1 of 120')).toBeInTheDocument()
  })

  it('only offers languages whose split file exists', async () => {
    renderView()
    await screen.findByRole('button', { name: 'en' })
    expect(screen.getByRole('button', { name: 'fr' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'ar' })).not.toBeInTheDocument()
  })

  it('shows the entity panel and filters by entity', async () => {
    renderView()
    await userEvent.click(await screen.findByRole('tab', { name: 'Entities' }))
    await userEvent.click(await screen.findByRole('button', { name: /party_size/ }))
    await waitFor(() => expect(datasetRequests().at(-1)!.get('entity')).toBe('party_size'))
    expect(screen.getByText('number words')).toBeInTheDocument()
  })

  it('shows the slot panel, legend and below-target hint for a selected intent', async () => {
    const few = (url: string) => {
      const body = fakeDataset(url)
      return json({ ...body, facets: { ...body.facets, intents: { 'reservation.create': 2, 'reservation.cancel': 60 } } })
    }
    renderView('/demo/data?intent=reservation.create', detail, few)
    const panel = await screen.findByRole('complementary', { name: 'Slots' })
    expect(within(panel).getByText('required')).toBeInTheDocument()
    expect(await screen.findByText('Add 38 more utterances to reach the train target.')).toBeInTheDocument()
    expect(screen.getByLabelText('Tags')).toBeInTheDocument()
  })

  it('clears every filter at once', async () => {
    renderView('/demo/data?intent=reservation.create&entity=party_size&q=book&page=1')
    await screen.findByText('12 of 120') // e3, e13, …, e113
    await userEvent.click(screen.getByRole('button', { name: 'Clear filters' }))
    await waitFor(() => expect(screen.getByTestId('search')).toHaveTextContent(/^$/))
    expect(screen.getByRole('searchbox', { name: 'Search utterances' })).toHaveValue('')
  })

  it('shows the empty state without fetching when no language has the split', async () => {
    const noEval = { ...detail, datasets: { en: { train: true, eval: false } } }
    renderView('/demo/data?split=eval', noEval)
    expect(await screen.findByText(/No eval data/)).toBeInTheDocument()
    expect(datasetRequests()).toHaveLength(0)
  })

  it('keeps paging after a whitespace-only search', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search utterances' }), ' ')
    await new Promise((r) => setTimeout(r, 400))
    fireEvent.keyDown(document.body, { key: ']' })
    expect(await screen.findByText('book for 51 people')).toBeInTheDocument()
    await new Promise((r) => setTimeout(r, 400))
    expect(screen.getByTestId('search')).toHaveTextContent('page=2')
  })

  it('pages with [ and ] typed through Option / AltGr (AZERTY)', async () => {
    renderView()
    await screen.findByText('book for 1 people')
    fireEvent.keyDown(document.body, { key: ']', altKey: true, shiftKey: true })
    expect(await screen.findByText('book for 51 people')).toBeInTheDocument()
    fireEvent.keyDown(document.body, { key: '[', altKey: true, ctrlKey: true }) // Windows AltGr
    expect(await screen.findByText('book for 1 people')).toBeInTheDocument()
  })
})
