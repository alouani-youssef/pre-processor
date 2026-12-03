import { Suspense } from 'react'
import { Link, Outlet, useLocation, useNavigate, useParams } from 'react-router-dom'
import { useOntology, useUseCases, useVersions } from '../../api/queries'
import { Badge } from '../../components/Badge'
import { ErrorBoundary } from '../../components/ErrorBoundary'
import { StateView } from '../../components/StateView'
import { Tabs } from '../../components/Tabs'

const TABS = ['data', 'config', 'models'] as const

/** Full-viewport frame: a top bar, then the current view filling the rest of the height. */
export function UseCaseShell() {
  const { useCase = '' } = useParams()
  const { pathname } = useLocation()
  const navigate = useNavigate()
  const detail = useOntology(useCase)
  const useCases = useUseCases()
  const versions = useVersions(useCase, { poll: false })

  const tab = TABS.find((t) => pathname.split('/').includes(t)) ?? 'data'
  const names = (useCases.data?.use_cases ?? []).filter((u) => u.valid).map((u) => u.name)
  if (!names.includes(useCase)) names.unshift(useCase)
  const active = versions.data?.versions.find((v) => v.active === true)

  return (
    <div className="shell">
      <header className="topbar">
        <Link to="/" className="topbar-home" title="All use cases">
          Studio
        </Link>
        <select
          className="topbar-switcher"
          aria-label="Use case"
          value={useCase}
          onChange={(e) => navigate(`/${encodeURIComponent(e.target.value)}/${tab}`)}
        >
          {names.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
        {detail.data && <Badge tone="info">ontology v{detail.data.ontology_version}</Badge>}
        <Tabs
          items={[
            { to: 'data', label: 'Data' },
            { to: 'config', label: 'Config' },
            { to: 'models', label: 'Models' },
          ]}
        />
        <div id="shell-toolbar" className="topbar-toolbar" />
        <div className="topbar-model">
          {active ? (
            <>
              <Link to={`models/${encodeURIComponent(active.version)}`}>{active.version}</Link>
              <Badge tone="success">active</Badge>
              {active.loaded === true && <Badge tone="info">loaded</Badge>}
            </>
          ) : (
            versions.data && <span className="muted">no active model</span>
          )}
        </div>
      </header>
      <main className="shell-main">
        <StateView loading={detail.isPending} error={detail.error}>
          <ErrorBoundary resetKey={pathname}>
            <Suspense fallback={<StateView loading />}>
              <Outlet context={detail.data} />
            </Suspense>
          </ErrorBoundary>
        </StateView>
      </main>
    </div>
  )
}
