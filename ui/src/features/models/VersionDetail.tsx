import { useMetrics, useOntology, useTrainingRecord } from '../../api/queries'
import type { VersionInfo } from '../../api/types'
import { StateView } from '../../components/StateView'
import { EvaluationReport } from './EvaluationReport'
import { TrainingPanel } from './TrainingPanel'
import { text } from './format'

export function VersionDetail({ useCase, version }: { useCase: string; version: VersionInfo }) {
  const metrics = useMetrics(version.model, version.has_artifacts, version.has_evaluation)
  const record = useTrainingRecord(version.model, version.has_training_record)
  const ontology = useOntology(useCase)
  const report = metrics.data?.evaluation ?? null

  return (
    <div>
      <h2>{version.version}</h2>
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
              <EvaluationReport report={report} configuredIntentThreshold={ontology.data?.ontology.thresholds?.intent} />
            )}
          </StateView>
        </>
      )}
    </div>
  )
}
