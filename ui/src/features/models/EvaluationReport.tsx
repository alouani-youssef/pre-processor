import { Stat } from '../../components/Stat'
import type {
  EvaluationReport as Report,
  IntentMetrics,
  LanguageEvaluation,
  PerClassMetrics,
} from '../../api/types'
import { MetricTable, VALUE_COLUMNS, type MetricColumn } from './MetricTable'
import { ThresholdSweepChart } from './ThresholdSweepChart'
import { count, isRecord, pct, withF1 } from './format'

function withComputedF1(map: Record<string, Partial<PerClassMetrics>> | undefined) {
  return Object.fromEntries(Object.entries(map ?? {}).map(([k, v]) => [k, withF1(v)]))
}

function IntentTiles({ intent }: { intent: IntentMetrics | undefined }) {
  return (
    <div className="stat-row">
      <Stat label="Intent accuracy (argmax)" value={pct(intent?.argmax?.accuracy)} />
      <Stat label="Intent macro-F1 (argmax)" value={pct(intent?.argmax?.macro_f1)} />
      <Stat label="Intent accuracy (thresholded)" value={pct(intent?.thresholded?.accuracy)} />
      <Stat label="Intent macro-F1 (thresholded)" value={pct(intent?.thresholded?.macro_f1)} />
      <Stat label="None rejection" value={pct(intent?.none_rejection)} />
      <Stat label="False rejection" value={pct(intent?.false_rejection)} />
    </div>
  )
}

const LABEL_PCT = new Set(['precision', 'recall', 'f1', 'accuracy', 'macro_f1'])

/** Label metrics have no fixed shape: show every numeric field of each label. */
function LabelMetrics({ labels }: { labels: Record<string, unknown> }) {
  const rows = Object.fromEntries(Object.entries(labels).filter(([, v]) => isRecord(v))) as Record<string, Record<string, unknown>>
  const keys = [...new Set(Object.values(rows).flatMap((r) => Object.keys(r).filter((k) => typeof r[k] === 'number')))]
  if (keys.length === 0) return null
  const columns: MetricColumn[] = keys.map((key) => ({ key, header: key, format: LABEL_PCT.has(key) ? pct : count }))
  return (
    <>
      <h4>Labels</h4>
      <MetricTable label="Label" rows={rows} columns={columns} />
    </>
  )
}

function LanguageReport({
  lang,
  configuredThreshold,
  recommended,
}: {
  lang: LanguageEvaluation
  configuredThreshold: number | undefined
  recommended: Record<string, number> | undefined
}) {
  const span = lang.slots_span
  const value = lang.slots_value
  const states = value?.states
  return (
    <div>
      <section aria-label="Headline metrics" className="stat-block">
        <IntentTiles intent={lang.intent} />
        <div className="stat-row">
          <Stat label="Slot span precision" value={pct(span?.micro?.precision)} />
          <Stat label="Slot span recall" value={pct(span?.micro?.recall)} />
          <Stat label="Slot span F1" value={pct(span?.micro?.f1)} />
          <Stat label="Slot value accuracy" value={pct(value?.accuracy)} />
        </div>
      </section>

      <h4>Threshold sweep</h4>
      <ThresholdSweepChart
        sweep={lang.intent?.sweep}
        configured={configuredThreshold}
        best={lang.calibration?.intent_threshold?.best_threshold}
      />

      <h4>Intents</h4>
      <MetricTable label="Intent" rows={withComputedF1(lang.intent?.per_intent)} />

      <details>
        <summary>Base classifier</summary>
        <IntentTiles intent={lang.intent_base} />
        <MetricTable label="Intent" rows={withComputedF1(lang.intent_base?.per_intent)} />
      </details>

      <h4>Slots (span)</h4>
      <MetricTable label="Slot" rows={withComputedF1(span?.per_slot)} />

      <h4>Slots (value)</h4>
      <MetricTable label="Slot" rows={value?.per_slot} columns={VALUE_COLUMNS} />
      {states && (
        <p className="state-counts">
          Value states:{' '}
          {Object.entries(states)
            .map(([k, v]) => `${k} ${count(v)}`)
            .join(' · ')}
        </p>
      )}

      {lang.labels && <LabelMetrics labels={lang.labels} />}

      <h4>Recommended thresholds</h4>
      {recommended && Object.keys(recommended).length > 0 ? (
        <ul className="plain-list">
          {Object.entries(recommended).map(([k, v]) => (
            <li key={k}>
              {k}: {count(v)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">—</p>
      )}
    </div>
  )
}

/** Language codes present in an evaluation report, in report order. */
export function reportLanguages(report: Report | null | undefined): string[] {
  return Object.keys(report?.languages ?? {})
}

/** The language picker; the caller places it (the version header). */
export function LanguageSwitch({ languages, value, onChange }: { languages: string[]; value: string; onChange: (lang: string) => void }) {
  return (
    <div className="lang-switch seg" role="group" aria-label="Language">
      {languages.map((l) => (
        <button key={l} type="button" aria-pressed={l === value} onClick={() => onChange(l)}>
          {l}
        </button>
      ))}
    </div>
  )
}

export function EvaluationReport({
  report,
  lang,
  configuredIntentThreshold,
}: {
  report: Report
  /** One of `reportLanguages(report)`. */
  lang: string | undefined
  configuredIntentThreshold: number | undefined
}) {
  if (!lang || !report.languages?.[lang]) return <p className="muted">No languages in this report</p>
  return (
    <LanguageReport
      lang={report.languages[lang]}
      configuredThreshold={configuredIntentThreshold}
      recommended={report.recommended_thresholds}
    />
  )
}
