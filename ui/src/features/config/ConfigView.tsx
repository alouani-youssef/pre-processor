import { useParams } from 'react-router-dom'
import { useOntology } from '../../api/queries'
import { StateView } from '../../components/StateView'
import { EntitiesSection } from './EntitiesSection'
import { IntentsSection } from './IntentsSection'
import { LabelsSection } from './LabelsSection'
import { SlotsSection } from './SlotsSection'
import { ThresholdsSection } from './ThresholdsSection'
import styles from './Config.module.css'

export function ConfigView() {
  const { useCase = '' } = useParams()
  const detail = useOntology(useCase)
  const ontology = detail.data?.ontology

  return (
    <StateView loading={detail.isPending} error={detail.error}>
      {detail.data && ontology && (
        <div>
          <ThresholdsSection useCase={useCase} thresholds={ontology.thresholds ?? {}} />
          <IntentsSection ontology={ontology} />
          <EntitiesSection ontology={ontology} />
          <LabelsSection ontology={ontology} />
          <SlotsSection ontology={ontology} />
          <footer className={styles.footer}>
            Ontology v{detail.data.ontology_version} · revision {detail.data.revision.slice(0, 12)}
          </footer>
        </div>
      )}
    </StateView>
  )
}
