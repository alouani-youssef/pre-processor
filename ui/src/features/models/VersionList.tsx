import { Link } from 'react-router-dom'
import type { VersionInfo } from '../../api/types'
import { Badge, type BadgeTone } from '../../components/Badge'

const TRAINING_TONE: Record<string, BadgeTone> = { succeeded: 'success', failed: 'danger', training: 'info', queued: 'warning' }
const EVAL_TONE: Record<string, BadgeTone> = { succeeded: 'success', failed: 'danger', running: 'info', pending: 'warning', skipped: 'neutral' }

export function VersionList({ useCase, versions, selected }: { useCase: string; versions: VersionInfo[]; selected: string }) {
  return (
    <ul className="version-list" aria-label="Versions">
      {versions.map((v) => (
        <li key={v.version} className={v.version === selected ? 'version-item selected' : 'version-item'}>
          <Link to={`/${encodeURIComponent(useCase)}/models/${encodeURIComponent(v.version)}`} aria-current={v.version === selected ? 'true' : undefined}>
            {v.version}
          </Link>
          <span className="card-row">
            {v.status === null ? <Badge>—</Badge> : <Badge tone={TRAINING_TONE[v.status] ?? 'neutral'}>{v.status}</Badge>}
            {v.active === true && <Badge tone="success">active</Badge>}
            {v.loaded === true && <Badge tone="info">loaded</Badge>}
            {v.evaluation && <Badge tone={EVAL_TONE[v.evaluation.status] ?? 'neutral'}>eval: {v.evaluation.status}</Badge>}
          </span>
        </li>
      ))}
    </ul>
  )
}
