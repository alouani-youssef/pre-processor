import { useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useParams } from 'react-router-dom'
import { useDatasetPage, useOntology } from '../../api/queries'
import type { DatasetQuery } from '../../api/types'
import { SplitPane } from '../../components/SplitPane'
import { StateView } from '../../components/StateView'
import { DataToolbar } from './DataToolbar'
import { EntityPanel } from './EntityPanel'
import { EntitySidebar } from './EntitySidebar'
import { FileIssues } from './FileIssues'
import { IntentSidebar } from './IntentSidebar'
import { SlotPanel } from './SlotPanel'
import { TagLegend } from './TagLegend'
import { UtteranceList } from './UtteranceList'
import { UTTERANCE_TARGET, facetList } from './dataSelectors'
import { useDataUrlState } from './useDataUrlState'
import styles from './DataView.module.css'

type SideTab = 'intents' | 'entities'

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  return target.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)
}

/** The shell's toolbar slot, once mounted; `null` when rendered outside the shell. */
function useToolbarSlot(): HTMLElement | null | undefined {
  const [slot, setSlot] = useState<HTMLElement | null | undefined>(undefined)
  useEffect(() => setSlot(document.getElementById('shell-toolbar')), [])
  return slot
}

export function DataView() {
  const { useCase = '' } = useParams()
  const detail = useOntology(useCase)
  const state = useDataUrlState()
  const { split, page, size, set } = state
  const [sideTab, setSideTab] = useState<SideTab>(state.entity ? 'entities' : 'intents')
  const [sideFilter, setSideFilter] = useState('')
  const searchRef = useRef<HTMLInputElement>(null)
  const toolbarSlot = useToolbarSlot()

  const ontology = detail.data?.ontology
  const datasets = detail.data?.datasets ?? {}
  const declared = ontology?.languages
  const langs = Object.keys(datasets).filter((l) => datasets[l]?.[split] && (!declared || declared.includes(l)))
  const lang = state.lang && langs.includes(state.lang) ? state.lang : (langs[0] ?? '')

  const query = useMemo<DatasetQuery>(
    () => ({
      offset: (page - 1) * size,
      limit: size,
      ...(state.q && { q: state.q }),
      ...(state.intent && { intent: state.intent }),
      ...(state.entity && { entity: state.entity }),
      ...(state.role && { role: state.role }),
      ...(state.label && { label: state.label }),
      ...(state.issues && { issues: state.issues }),
    }),
    [page, size, state.q, state.intent, state.entity, state.role, state.label, state.issues],
  )
  const dataset = useDatasetPage(useCase, lang, split, query)
  const data = dataset.data
  const settled = data !== undefined && !dataset.isPlaceholderData
  const pageCount = data ? Math.max(1, Math.ceil(data.total / size)) : 1

  // A page past the end (a stale link, or rows that disappeared) lands on the last page.
  useEffect(() => {
    if (settled && page > pageCount) set({ page: pageCount })
  }, [settled, page, pageCount, set])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Alt/Option (and Windows AltGr = Ctrl+Alt) type `[` `]` on AZERTY layouts: match on e.key.
      if (e.metaKey || (e.ctrlKey && !e.altKey) || isTyping(e.target)) return
      if (e.key === '/') {
        e.preventDefault()
        searchRef.current?.focus()
      } else if (e.key === '[' && page > 1) set({ page: page - 1 })
      else if (e.key === ']' && page < pageCount) set({ page: page + 1 })
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [page, pageCount, set])

  if (!ontology) return <StateView loading={detail.isPending} error={detail.error} />

  const toggles = (
    <div className={styles.toggles}>
      <div className="seg" role="group" aria-label="Language">
        {langs.map((l) => (
          <button key={l} type="button" aria-pressed={l === lang} onClick={() => set({ lang: l })}>
            {l}
          </button>
        ))}
      </div>
      <div className="seg" role="group" aria-label="Split">
        {(['train', 'eval'] as const).map((s) => (
          <button key={s} type="button" aria-pressed={s === split} onClick={() => set({ split: s })}>
            {s}
          </button>
        ))}
      </div>
    </div>
  )

  const intents = facetList(
    ontology.intents.map((i) => i.name),
    data?.facets.intents,
    state.intent,
  )
  const entities = facetList(
    ontology.entities.map((e) => e.name),
    data?.facets.entities,
    state.entity,
  )
  const onlyIntent = state.intent && !state.q && !state.entity && !state.role && !state.label && !state.issues
  const missing = state.intent ? UTTERANCE_TARGET[split] - (data?.facets.intents[state.intent] ?? 0) : 0

  const sidebar = (
    <nav aria-label="Browse" className={styles.sidebar}>
      <div role="tablist" className={styles.sideTabs}>
        {(['intents', 'entities'] as const).map((t) => (
          <button
            key={t}
            role="tab"
            type="button"
            aria-selected={sideTab === t}
            className={sideTab === t ? styles.activeTab : styles.tab}
            onClick={() => setSideTab(t)}
          >
            {t === 'intents' ? 'Intents' : 'Entities'}
          </button>
        ))}
      </div>
      <input
        type="search"
        placeholder="Filter list…"
        aria-label="Filter list"
        value={sideFilter}
        onChange={(e) => setSideFilter(e.target.value)}
        className={styles.filter}
      />
      {sideTab === 'intents' ? (
        <IntentSidebar
          items={intents}
          selected={state.intent}
          filter={sideFilter}
          onSelect={(name) => set({ intent: name === state.intent ? null : name })}
        />
      ) : (
        <EntitySidebar
          ontology={ontology}
          items={entities}
          selected={state.entity}
          filter={sideFilter}
          onSelect={(name) => set({ entity: name === state.entity ? null : name })}
        />
      )}
    </nav>
  )

  const showEntity = sideTab === 'entities'
  const panel = (
    <section aria-label={showEntity ? 'Entity' : 'Slots'} role="complementary">
      <h2 className={styles.panelTitle}>{showEntity ? 'Entity' : 'Slots'}</h2>
      {showEntity ? (
        state.entity ? (
          <EntityPanel ontology={ontology} entity={state.entity} />
        ) : (
          <p className="muted">Select an entity to see its definition.</p>
        )
      ) : state.intent ? (
        <SlotPanel ontology={ontology} intent={state.intent} />
      ) : (
        <p className="muted">Select an intent to see its slots.</p>
      )}
    </section>
  )

  return (
    <>
      {toolbarSlot ? createPortal(toggles, toolbarSlot) : toolbarSlot === null && toggles}
      <SplitPane id="data" left={sidebar} right={panel} defaultLeft={260} defaultRight={300}>
        {lang === '' ? (
          <StateView empty emptyMessage={`No ${split} data for this use case.`} />
        ) : (
          <>
            <DataToolbar
              state={state}
              facets={data?.facets}
              total={data?.total}
              totalAll={data?.total_all}
              pageCount={pageCount}
              searchRef={searchRef}
            />
            <StateView loading={dataset.isPending} error={dataset.error}>
              {data && (
                <div aria-busy={dataset.isFetching} className={dataset.isPlaceholderData ? styles.stale : undefined}>
                  <FileIssues fileIssues={data.file_issues} totals={data.issue_totals} />
                  {onlyIntent && missing > 0 && (
                    <p className={styles.hint}>{`Add ${missing} more utterances to reach the ${split} target.`}</p>
                  )}
                  {state.intent && <TagLegend ontology={ontology} intent={state.intent} />}
                  {data.examples.length === 0 ? (
                    <p className="muted">No utterances match these filters.</p>
                  ) : (
                    <UtteranceList
                      examples={data.examples}
                      ontology={ontology}
                      offset={data.offset}
                      showIntent={!state.intent}
                      q={state.q}
                    />
                  )}
                </div>
              )}
            </StateView>
          </>
        )}
      </SplitPane>
    </>
  )
}
