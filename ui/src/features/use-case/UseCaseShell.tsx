import { Link, Outlet, useParams } from 'react-router-dom'
import { useOntology } from '../../api/queries'
import { Badge } from '../../components/Badge'
import { StateView } from '../../components/StateView'
import { Tabs } from '../../components/Tabs'

export function UseCaseShell() {
  const { useCase = '' } = useParams()
  const detail = useOntology(useCase)

  return (
    <main className="page">
      <header className="shell-header">
        <Link to="/" className="back">← Use cases</Link>
        <h1>{useCase}</h1>
        {detail.data && <Badge tone="info">v{detail.data.ontology_version}</Badge>}
      </header>
      <Tabs
        items={[
          { to: 'data', label: 'Data' },
          { to: 'config', label: 'Config' },
          { to: 'models', label: 'Models' },
        ]}
      />
      <StateView loading={detail.isPending} error={detail.error}>
        <Outlet context={detail.data} />
      </StateView>
    </main>
  )
}
