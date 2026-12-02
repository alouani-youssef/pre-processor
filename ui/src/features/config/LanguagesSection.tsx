import type { UseCaseDetailResponse } from '../../api/types'
import { Badge } from '../../components/Badge'
import { Table } from '../../components/Table'
import styles from './Config.module.css'

/** Declared languages with the dataset files present for each. */
export function LanguagesSection({ detail }: { detail: UseCaseDetailResponse }) {
  const languages = detail.ontology.languages ?? []
  const availability = (lang: string, split: 'train' | 'eval') => detail.datasets[lang]?.[split] === true
  return (
    <section className={styles.section}>
      <h2>Languages</h2>
      {languages.length === 0 ? (
        <p className="muted">No languages declared.</p>
      ) : (
        <Table
          rows={languages}
          rowKey={(l) => l}
          columns={[
            { header: 'Language', render: (l) => <strong>{l}</strong> },
            {
              header: 'Datasets',
              render: (l) => (
                <span className={styles.chips}>
                  {(['train', 'eval'] as const).map((split) =>
                    availability(l, split) ? (
                      <Badge key={split} tone="success">
                        {split}
                      </Badge>
                    ) : (
                      <Badge key={split}>{`no ${split}`}</Badge>
                    ),
                  )}
                </span>
              ),
            },
          ]}
        />
      )}
    </section>
  )
}
