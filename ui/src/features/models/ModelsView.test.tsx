import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { ModelsView } from './ModelsView'
import type { VersionInfo } from '../../api/types'
import { VersionDetail } from './VersionDetail'
import { metrics, trainingRecord } from './fixtures'

const ontology = {
  name: 'reservation_management',
  version: 4,
  languages: ['en', 'fr'],
  thresholds: { language: 0.5, intent: 0.5, slot: 0.5 },
  intents: [],
  entities: [],
  labels: [],
  slots: {},
}
const detail = { name: 'reservation_management', ontology_version: 4, revision: 'abc', ontology, datasets: {} }

const base = {
  model: 'rm:v1.0.0',
  version: 'v1.0.0',
  status: 'succeeded',
  error: null,
  submitted_at: '2026-12-02T13:00:00Z',
  started_at: '2026-12-02T13:01:00Z',
  finished_at: '2026-12-02T13:46:00Z',
  evaluation: { status: 'succeeded' },
  has_artifacts: true,
  has_training_record: true,
  has_evaluation: true,
  active: true,
  loaded: true,
}
const v2 = { ...base, model: 'rm:v2.0.0', version: 'v2.0.0', active: false, loaded: false }
const failed = {
  ...base,
  model: 'rm:v3.0.0',
  version: 'v3.0.0',
  status: 'failed',
  error: 'boom',
  evaluation: null,
  has_artifacts: false,
  has_training_record: false,
  has_evaluation: false,
  active: false,
  loaded: false,
}

function json(body: unknown) {
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))
}

let fetchMock: ReturnType<typeof vi.fn>

function renderView(versions: unknown[], metricsBody: unknown = metrics, path = '/rm/models') {
  fetchMock = vi.fn((url: string) => {
    if (url.includes('/versions')) return json({ use_case: 'rm', versions })
    if (url.includes('/v1/metrics')) return json(metricsBody)
    if (url.includes('/training')) return json(trainingRecord)
    return json(detail)
  })
  vi.stubGlobal('fetch', fetchMock)
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/:useCase/models/:version?" element={<ModelsView />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

const urls = () => fetchMock.mock.calls.map((c) => String(c[0]))
const headline = () => screen.findByRole('region', { name: 'Headline metrics' })

afterEach(() => vi.unstubAllGlobals())

describe('ModelsView', () => {
  it('lists versions in API order with badges', async () => {
    renderView([{ ...v2, active: false }, base, failed])
    const list = await screen.findByRole('list', { name: 'Versions' })
    const items = within(list).getAllByRole('listitem')
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining('v2.0.0'),
      expect.stringContaining('v1.0.0'),
      expect.stringContaining('v3.0.0'),
    ])
    expect(within(items[1]).getByText('active')).toBeInTheDocument()
    expect(within(items[1]).getByText('loaded')).toBeInTheDocument()
    expect(within(items[2]).getByText('failed')).toBeInTheDocument()
    expect(within(items[0]).queryByText('active')).not.toBeInTheDocument()
  })

  it('selects the active version by default', async () => {
    renderView([v2, base])
    expect(await screen.findByRole('heading', { name: 'v1.0.0' })).toBeInTheDocument()
    await waitFor(() => expect(urls().some((u) => u.includes('model=rm%3Av1.0.0'))).toBe(true))
    expect(urls().some((u) => u.includes('model=rm%3Av2.0.0'))).toBe(false)
  })

  it('falls back to the first version and honours the URL', async () => {
    renderView([{ ...v2, active: null }, { ...base, active: null }])
    expect(await screen.findByRole('heading', { name: 'v2.0.0' })).toBeInTheDocument()
  })

  it('selects the version in the URL', async () => {
    renderView([v2, base], metrics, '/rm/models/v2.0.0')
    expect(await screen.findByRole('heading', { name: 'v2.0.0' })).toBeInTheDocument()
  })

  it('shows intent argmax accuracy as a percentage and switches language', async () => {
    renderView([base])
    const tiles = await headline()
    await within(tiles).findByText('91.9%')
    expect(within(tiles).queryByText('92.3%')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'fr' }))
    expect(within(await headline()).getByText('92.3%')).toBeInTheDocument()
    expect(within(await headline()).queryByText('91.9%')).not.toBeInTheDocument()
  })

  it('shows training details and per-language training metrics', async () => {
    renderView([base])
    expect(await screen.findByText('2026-12-02T13:46:28.939414+00:00')).toBeInTheDocument()
    expect(screen.getByText(/289ce9a2d93e/)).toHaveAttribute('title', trainingRecord.training_fingerprint)
    expect(await screen.findByText('train:en')).toBeInTheDocument()
    expect(screen.getAllByText(/epochs run/i).length).toBeGreaterThan(0)
  })

  it('shows the error of a failed version and sends no metrics request', async () => {
    renderView([failed], metrics, '/rm/models/v3.0.0')
    expect(await screen.findByText('boom')).toBeInTheDocument()
    expect(screen.getByText('No model files for this version')).toBeInTheDocument()
    expect(urls().some((u) => u.includes('/v1/metrics'))).toBe(false)
    expect(urls().some((u) => u.includes('/training'))).toBe(false)
  })

  it('shows an empty state when the version is not evaluated', async () => {
    renderView([{ ...base, has_evaluation: false, evaluation: null }], { ...metrics, evaluation: null, evaluated_at: null })
    expect(await screen.findByText('Not evaluated yet')).toBeInTheDocument()
  })

  it('renders a report missing slots_value and other sections', async () => {
    const lang = { language: 'en', examples: 3, intent: { argmax: { accuracy: 0.5 } } }
    renderView([base], { ...metrics, evaluation: { use_case: 'rm', ontology_version: 4, languages: { en: lang } } })
    const tiles = await headline()
    expect(within(tiles).getByText('50.0%')).toBeInTheDocument()
    expect(within(tiles).getAllByText('—').length).toBeGreaterThan(0)
  })
})

describe('VersionDetail', () => {
  it('refetches metrics when the evaluation appears', async () => {
    fetchMock = vi.fn((url: string) => {
      if (url.includes('/v1/metrics')) return json(metrics)
      if (url.includes('/training')) return json(trainingRecord)
      return json(detail)
    })
    vi.stubGlobal('fetch', fetchMock)
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    const ui = (v: typeof base) => (
      <QueryClientProvider client={client}>
        <VersionDetail useCase="rm" version={v as VersionInfo} />
      </QueryClientProvider>
    )
    const { rerender } = render(ui({ ...base, has_evaluation: false }))
    await waitFor(() => expect(urls().filter((u) => u.includes('/v1/metrics'))).toHaveLength(1))
    rerender(ui({ ...base, has_evaluation: true }))
    await waitFor(() => expect(urls().filter((u) => u.includes('/v1/metrics'))).toHaveLength(2))
  })

  it('puts the language switch in the version header', async () => {
    renderView([base])
    const heading = await screen.findByRole('heading', { name: base.version })
    const header = heading.closest('header')!
    const group = await within(header).findByRole('group', { name: 'Language' })
    await userEvent.click(within(group).getByRole('button', { name: 'fr' }))
    expect(within(await headline()).getByText('92.3%')).toBeInTheDocument()
  })
})
