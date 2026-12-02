import { useMetrics, useVersions } from '../../api/queries'
import { Table } from '../../components/Table'
import styles from './Config.module.css'

const KINDS = ['language', 'intent', 'slot']

export function ThresholdsSection({ useCase, thresholds }: { useCase: string; thresholds: Record<string, number> }) {
  const versions = useVersions(useCase, { poll: false })
  const list = versions.data?.versions ?? []
  const source = list.find((v) => v.active === true) ?? list.find((v) => v.has_evaluation)
  const metrics = useMetrics(source?.model ?? '', !!source && source.has_artifacts && source.has_evaluation, true)
  const recommended = source ? metrics.data?.evaluation?.recommended_thresholds : undefined
  const fmt = (n: number | undefined) => (n === undefined ? '—' : String(n))

  return (
    <section className={styles.section}>
      <h2>Thresholds</h2>
      <Table
        rows={KINDS}
        rowKey={(k) => k}
        columns={[
          { header: 'Threshold', render: (k) => k },
          { header: 'Configured', render: (k) => fmt(thresholds[k]) },
          {
            header: source ? `Recommended (${source.model})` : 'Recommended',
            render: (k) => fmt(recommended?.[k]),
          },
        ]}
      />
    </section>
  )
}
