import { Link } from 'react-router-dom'
import { useModels, useUseCases } from '../../api/queries'
import type { UseCaseInfo } from '../../api/types'
import { Badge } from '../../components/Badge'
import { StateView } from '../../components/StateView'

function versionOf(model: string): string {
  return model.slice(model.indexOf(':') + 1)
}

function DatasetGrid({ useCase }: { useCase: UseCaseInfo }) {
  const languages = Object.keys(useCase.datasets)
  if (languages.length === 0) return null
  return (
    <table className="grid" aria-label={`${useCase.name} datasets`}>
      <thead>
        <tr>
          <th></th>
          <th>train</th>
          <th>eval</th>
        </tr>
      </thead>
      <tbody>
        {languages.map((lang) => (
          <tr key={lang}>
            <th>{lang}</th>
            {(['train', 'eval'] as const).map((split) => {
              const present = useCase.datasets[lang][split] === true
              return (
                <td key={split} aria-label={`${useCase.name} ${lang} ${split} ${present ? 'present' : 'missing'}`}>
                  {present ? '✓' : '—'}
                </td>
              )
            })}
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function ValidCard({ useCase, activeModels }: { useCase: UseCaseInfo; activeModels: Set<string> | null }) {
  return (
    <li className="card">
      <Link to={`/${useCase.name}/data`} className="card-title">
        {useCase.name}
      </Link>
      <div className="card-row">
        <Badge tone="info">v{useCase.ontology_version}</Badge>
        {useCase.languages.map((lang) => (
          <Badge key={lang}>{lang}</Badge>
        ))}
      </div>
      <DatasetGrid useCase={useCase} />
      <div className="card-row">
        {useCase.models.length === 0 && <span className="muted">No models</span>}
        {useCase.models.map((model) => (
          <span key={model} className="model-chip">
            <span>{versionOf(model)}</span>
            {activeModels?.has(model) && <Badge tone="success">active</Badge>}
          </span>
        ))}
      </div>
    </li>
  )
}

function InvalidCard({ useCase }: { useCase: UseCaseInfo }) {
  return (
    <li className="card card-invalid">
      <span className="card-title">{useCase.name}</span>
      <Badge tone="danger">{useCase.error ?? 'invalid'}</Badge>
      <p>{useCase.error_message}</p>
    </li>
  )
}

export function UseCaseList() {
  const useCases = useUseCases()
  const models = useModels()
  const activeModels = models.data ? new Set(models.data.models.filter((m) => m.active).map((m) => m.model)) : null
  const items = useCases.data?.use_cases ?? []

  return (
    <main className="page">
      <h1>Use cases</h1>
      <StateView
        loading={useCases.isPending}
        error={useCases.error}
        empty={useCases.isSuccess && items.length === 0}
        emptyMessage="No use cases found."
      >
        <ul className="card-list">
          {items.map((uc) =>
            uc.valid ? (
              <ValidCard key={uc.name} useCase={uc} activeModels={activeModels} />
            ) : (
              <InvalidCard key={uc.name} useCase={uc} />
            ),
          )}
        </ul>
      </StateView>
    </main>
  )
}
