import { useState } from 'react'
import { useMetrics, useOntology, useTrainingRecord } from '../../api/queries'
import type { VersionInfo } from '../../api/types'
import { StateView } from '../../components/StateView'
import { Badge } from '../../components/Badge'
import { EvaluationReport, LanguageSwitch, reportLanguages } from './EvaluationReport'
import { TrainingPanel } from './TrainingPanel'
import { text } from './format'

export function VersionDetail({ useCase, version }: { useCase: string; version: VersionInfo }) {
  const metrics = useMetrics(version.model, version.has_artifacts, version.has_evaluation)
  const record = useTrainingRecord(version.model, version.has_training_record)
  const ontology = useOntology(useCase)
  const report = metrics.data?.evaluation ?? null
  const languages = reportLanguages(report)
  const [picked, setPicked] = useState<string | null>(null)
  const lang = picked && languages.includes(picked) ? picked : languages[0]

  return (
    <div>
      <header className="detail-header">
        <h2>{version.version}</h2>
        {version.active === true && <Badge tone="success">active</Badge>}
        {version.loaded === true && <Badge tone="info">loaded</Badge>}
        <span className="detail-header-spacer" />
        {lang && <LanguageSwitch languages={languages} value={lang} onChange={setPicked} />}
      </header>
      {version.status === 'failed' && (
        <div className="error-box" role="alert">
          {version.error ?? 'Training failed'}
        </div>
      )}
      <dl className="kv">
        <dt>Training</dt>
        <dd>{text(version.status)}</dd>
        <dt>Submitted</dt>
        <dd>{text(version.submitted_at)}</dd>
        <dt>Started</dt>
        <dd>{text(version.started_at)}</dd>
        <dt>Finished</dt>
        <dd>{text(version.finished_at)}</dd>
        <dt>Evaluation</dt>
        <dd>{text(version.evaluation?.status)}</dd>
        {version.evaluation?.error && (
          <>
            <dt>Evaluation error</dt>
            <dd className="error-text">{version.evaluation.error}</dd>
          </>
        )}
      </dl>

      {!version.has_artifacts ? (
        <p className="state state-empty">No model files for this version</p>
      ) : (
        <>
          <TrainingPanel record={record.data} training={metrics.data?.training} />
          <h3>Evaluation</h3>
          <StateView loading={metrics.isPending} error={metrics.error} empty={!report} emptyMessage="Not evaluated yet">
            {report && (
              <EvaluationReport report={report} lang={lang} configuredIntentThreshold={ontology.data?.ontology.thresholds?.intent} />
            )}
          </StateView>
        </>
      )}
    </div>
  )
}
