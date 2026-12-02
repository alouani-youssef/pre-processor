import { useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { useDataset, useOntology } from '../../api/queries'
import { StateView } from '../../components/StateView'
import { EntityPanel } from './EntityPanel'
import { EntitySidebar } from './EntitySidebar'
import { IntentSidebar } from './IntentSidebar'
import { SlotPanel } from './SlotPanel'
import { TagLegend } from './TagLegend'
import { UtteranceList } from './UtteranceList'
import { UTTERANCE_TARGET, entityCounts, intentCounts, issuesByExample } from './dataSelectors'
import styles from './DataView.module.css'

type Split = 'train' | 'eval'

export function DataView() {
  const { useCase = '' } = useParams()
  const detail = useOntology(useCase)
  const [params, setParams] = useSearchParams()
  const [filter, setFilter] = useState('')

  const split: Split = params.get('split') === 'eval' ? 'eval' : 'train'
  const datasets = detail.data?.datasets ?? {}
  const declared = detail.data?.ontology.languages
  const langs = Object.keys(datasets).filter((l) => datasets[l]?.[split] && (!declared || declared.includes(l)))
  const requestedLang = params.get('lang')
  const lang = requestedLang && langs.includes(requestedLang) ? requestedLang : (langs[0] ?? '')

  const dataset = useDataset(useCase, lang, split)
  const ontology = detail.data?.ontology
  const examples = useMemo(() => dataset.data?.examples ?? [], [dataset.data])
  const issues = useMemo(() => dataset.data?.issues ?? [], [dataset.data])
  const byExample = useMemo(() => issuesByExample(issues), [issues])
  const iCounts = useMemo(() => (ontology ? intentCounts(examples, ontology) : new Map<string, number>()), [examples, ontology])
  const eCounts = useMemo(() => entityCounts(examples), [examples])

  const update = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v === null) next.delete(k)
      else next.set(k, v)
    }
    setParams(next, { replace: true })
  }

  const entity = params.get('entity')
  const intent = params.get('intent') ?? [...iCounts.keys()][0] ?? ''
  const onlyIssues = params.get('issues') === '1'
  const exampleIds = new Set(examples.map((ex) => ex.id))
  const fileIssues = issues.filter((i) => i.example_id == null || !exampleIds.has(i.example_id))
  const errors = issues.filter((i) => i.severity === 'error').length
  const warnings = issues.length - errors

  const visible = examples.filter((ex) => {
    if (onlyIssues && !byExample.has(ex.id)) return false
    return entity ? ex.spans.some((s) => !s.invalid && s.type === entity) : ex.intent === intent
  })

  const intentTotal = iCounts.get(intent) ?? 0
  const missing = UTTERANCE_TARGET[split] - intentTotal

  return (
    <StateView loading={detail.isPending} error={detail.error}>
      {ontology && (
        <div className={styles.layout}>
          <aside className={styles.sidebar} aria-label="Browse">
            <div role="tablist" className={styles.sideTabs}>
              <button
                role="tab"
                type="button"
                aria-selected={!entity}
                className={!entity ? styles.activeTab : styles.tab}
                onClick={() => update({ entity: null })}
              >
                Intents
              </button>
              <button
                role="tab"
                type="button"
                aria-selected={!!entity}
                className={entity ? styles.activeTab : styles.tab}
                onClick={() => update({ entity: ontology.entities[0]?.name ?? null, intent: null })}
              >
                Entities
              </button>
            </div>
            <input
              type="search"
              placeholder="Filter…"
              aria-label="Filter"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
              className={styles.filter}
            />
            {entity ? (
              <EntitySidebar
                ontology={ontology}
                counts={eCounts}
                selected={entity}
                filter={filter}
                onSelect={(name) => update({ entity: name })}
              />
            ) : (
              <IntentSidebar counts={iCounts} selected={intent} filter={filter} onSelect={(name) => update({ intent: name })} />
            )}
          </aside>

          <section className={styles.centre}>
            <div className={styles.toolbar}>
              <div className={styles.toggle}>
                {langs.map((l) => (
                  <button
                    key={l}
                    type="button"
                    aria-pressed={l === lang}
                    className={l === lang ? styles.on : undefined}
                    onClick={() => update({ lang: l })}
                  >
                    {l}
                  </button>
                ))}
              </div>
              <div className={styles.toggle}>
                {(['train', 'eval'] as const).map((s) => (
                  <button
                    key={s}
                    type="button"
                    aria-pressed={s === split}
                    className={s === split ? styles.on : undefined}
                    onClick={() => update({ split: s })}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
            <StateView
              loading={dataset.isPending && lang !== ''}
              error={lang === '' ? null : dataset.error}
              empty={lang === ''}
              emptyMessage={`No ${split} data for this use case.`}
            >
              <div className={styles.summary}>
                <span>
                  {visible.length} utterances
                  {onlyIssues ? ' with issues' : ''}
                </span>
                <span className={styles.issueCount}>{`${errors} errors · ${warnings} warnings`}</span>
                <label>
                  <input
                    type="checkbox"
                    checked={onlyIssues}
                    onChange={(e) => update({ issues: e.target.checked ? '1' : null })}
                  />{' '}
                  Only with issues
                </label>
              </div>
              {fileIssues.length > 0 && (
                <section aria-label="File issues" className={styles.fileIssues}>
                  <h3>File issues</h3>
                  <ul>
                    {fileIssues.map((i, n) => (
                      <li key={n} className={i.severity === 'error' ? 'error-text' : undefined}>
                        {`${i.severity}: ${i.message}`}
                        {i.example_id ? ` (${i.example_id})` : ''}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {!entity && missing > 0 && (
                <p className={styles.hint}>{`Add ${missing} more utterances to reach the ${split} target.`}</p>
              )}
              {!entity && <TagLegend ontology={ontology} intent={intent} />}
              {visible.length === 0 ? (
                <p className="muted">No utterances.</p>
              ) : (
                <UtteranceList examples={visible} ontology={ontology} issues={byExample} groupByIntent={!!entity} />
              )}
            </StateView>
          </section>

          <aside className={styles.panel} aria-label={entity ? 'Entity' : 'Slots'}>
            <h2>{entity ? 'Entity' : 'Slots'}</h2>
            {entity ? <EntityPanel ontology={ontology} entity={entity} /> : <SlotPanel ontology={ontology} intent={intent} />}
          </aside>
        </div>
      )}
    </StateView>
  )
}
