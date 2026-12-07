import type { MouseEvent } from 'react'
import { useParams } from 'react-router-dom'
import { useOntology } from '../../api/queries'
import { SplitPane } from '../../components/SplitPane'
import { StateView } from '../../components/StateView'
import { EntitiesSection } from './EntitiesSection'
import { IntentsSection } from './IntentsSection'
import { LabelsSection } from './LabelsSection'
import { LanguagesSection } from './LanguagesSection'
import { SlotsSection } from './SlotsSection'
import { ThresholdsSection } from './ThresholdsSection'
import styles from './Config.module.css'

const SECTIONS = [
  ['thresholds', 'Thresholds'],
  ['languages', 'Languages'],
  ['intents', 'Intents'],
  ['entities', 'Entities'],
  ['labels', 'Labels'],
  ['slots', 'Slots'],
] as const

function jump(e: MouseEvent<HTMLAnchorElement>, id: string) {
  const target = document.getElementById(id)
  if (!target?.scrollIntoView) return
  e.preventDefault()
  target.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

export function ConfigView() {
  const { useCase = '' } = useParams()
  const detail = useOntology(useCase)
  const data = detail.data
  const ontology = data?.ontology

  if (!data || !ontology) return <StateView loading={detail.isPending} error={detail.error} />

  const index = (
    <nav aria-label="Sections" className={styles.index}>
      <ul>
        {SECTIONS.map(([id, label]) => (
          <li key={id}>
            <a href={`#cfg-${id}`} onClick={(e) => jump(e, `cfg-${id}`)}>
              {label}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  )

  return (
    <SplitPane id="config" left={index} defaultLeft={200}>
      <div className={styles.content}>
        <div id="cfg-thresholds">
          <ThresholdsSection useCase={useCase} thresholds={ontology.thresholds ?? {}} />
        </div>
        <div id="cfg-languages">
          <LanguagesSection detail={data} />
        </div>
        <div id="cfg-intents">
          <IntentsSection ontology={ontology} />
        </div>
        <div id="cfg-entities">
          <EntitiesSection ontology={ontology} />
        </div>
        <div id="cfg-labels">
          <LabelsSection ontology={ontology} />
        </div>
        <div id="cfg-slots">
          <SlotsSection ontology={ontology} />
        </div>
        <footer className={styles.footer}>
          Ontology v{data.ontology_version} · revision {data.revision.slice(0, 12)}
        </footer>
      </div>
    </SplitPane>
  )
}
