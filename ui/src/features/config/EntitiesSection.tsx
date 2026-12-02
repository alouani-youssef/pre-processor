import type { Ontology, OntologyEntity } from '../../api/types'
import { Table } from '../../components/Table'
import { entityColor } from '../../theme/palette'
import { constraintText } from '../data/constraintText'
import styles from './Config.module.css'

function Aliases({ aliases }: { aliases: OntologyEntity['aliases'] }) {
  return (
    <>
      {Object.entries(aliases ?? {}).map(([lang, map]) => (
        <details key={lang}>
          <summary>aliases ({lang})</summary>
          <ul className={styles.aliases}>
            {Object.entries(map).map(([alias, canonical]) => (
              <li key={alias}>
                {alias} → {canonical}
              </li>
            ))}
          </ul>
        </details>
      ))}
    </>
  )
}

export function EntitiesSection({ ontology }: { ontology: Ontology }) {
  return (
    <section className={styles.section}>
      <h2>Entities</h2>
      <Table
        rows={ontology.entities}
        rowKey={(e) => e.name}
        columns={[
          {
            header: 'Entity',
            render: (e) => (
              <>
                <span className={styles.dot} style={{ background: entityColor(ontology, e.name) }} /> <strong>{e.name}</strong>
              </>
            ),
          },
          { header: 'Type', render: (e) => e.type },
          { header: 'Extractor hint', render: (e) => e.extractor_hint ?? '' },
          { header: 'Constraints', render: (e) => (e.constraints ? constraintText(e.constraints) : '') },
          {
            header: 'Allowed values',
            render: (e) => (
              <>
                <div className={styles.chips}>
                  {(e.allowed_values ?? []).map((v) => (
                    <span key={v} className={styles.chip}>
                      {v}
                    </span>
                  ))}
                </div>
                <Aliases aliases={e.aliases} />
              </>
            ),
          },
        ]}
      />
    </section>
  )
}
