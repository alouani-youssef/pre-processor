import type { ModelMetricsResponse, TrainingRecord } from '../../api/types'
import { Stat } from '../../components/Stat'
import { MetricTable } from './MetricTable'
import { count, pct, text, withF1 } from './format'

function shorten(fp: string) {
  return fp.length > 12 ? `${fp.slice(0, 12)}…` : fp
}

export function TrainingPanel({
  record,
  training,
}: {
  record: TrainingRecord | undefined
  training: ModelMetricsResponse['training'] | undefined
}) {
  const langs = [...new Set([...(record?.languages ?? []), ...Object.keys(training?.classifiers ?? {}), ...Object.keys(training?.slots ?? {})])]
  return (
    <section aria-label="Training">
      <h3>Training</h3>
      {record && (
        <dl className="kv">
          <dt>Created</dt>
          <dd>{text(record.created_at)}</dd>
          <dt>Ontology version</dt>
          <dd>{text(record.ontology_version)}</dd>
          <dt>Languages</dt>
          <dd>{record.languages?.join(', ') || '—'}</dd>
          <dt>Fingerprint</dt>
          <dd>
            {record.training_fingerprint ? (
              <code title={record.training_fingerprint}>{shorten(record.training_fingerprint)}</code>
            ) : (
              '—'
            )}
          </dd>
          <dt>Input checksums</dt>
          <dd>
            <ul className="plain-list">
              {Object.entries(record.input_checksums ?? {}).map(([k, v]) => (
                <li key={k}>
                  <span>{k}</span> <code title={v}>{shorten(v)}</code>
                </li>
              ))}
            </ul>
          </dd>
        </dl>
      )}
      {langs.map((lang) => {
        const intent = training?.classifiers?.[lang]?.intent
        const slots = training?.slots?.[lang]
        if (!intent && !slots) return null
        const perSlot = Object.fromEntries(Object.entries(slots?.eval?.per_slot ?? {}).map(([k, v]) => [k, withF1(v)]))
        return (
          <div key={lang} className="train-lang">
            <h4>{lang}</h4>
            <div className="stat-row">
              <Stat label="Intent train examples" value={count(intent?.train_examples)} />
              <Stat label="Intent eval examples" value={count(intent?.eval_examples)} />
              <Stat label="Argmax accuracy" value={pct(intent?.argmax?.accuracy)} />
              <Stat label="Argmax macro-F1" value={pct(intent?.argmax?.macro_f1)} />
              <Stat label="Thresholded accuracy" value={pct(intent?.thresholded?.accuracy)} />
              <Stat label="Thresholded macro-F1" value={pct(intent?.thresholded?.macro_f1)} />
            </div>
            <div className="stat-row">
              <Stat label="Slot train examples" value={count(slots?.train_examples)} />
              <Stat label="Slot dev examples" value={count(slots?.dev_examples)} />
              <Stat label="Slot eval examples" value={count(slots?.eval_examples)} />
              <Stat label="Epochs run" value={count(slots?.epochs_run)} />
            </div>
            <MetricTable label="Slot" rows={perSlot} />
          </div>
        )
      })}
    </section>
  )
}
