import type { Ontology } from '../../api/types'
import { Table } from '../../components/Table'
import styles from './Config.module.css'

export function IntentsSection({ ontology }: { ontology: Ontology }) {
  return (
    <section className={styles.section}>
      <h2>Intents</h2>
      <Table
        rows={ontology.intents}
        rowKey={(i) => i.name}
        columns={[
          { header: 'Intent', render: (i) => <strong>{i.name}</strong> },
          { header: 'Description', render: (i) => i.description ?? '' },
        ]}
      />
    </section>
  )
}
