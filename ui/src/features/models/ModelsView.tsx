import { useParams } from 'react-router-dom'
import { useVersions } from '../../api/queries'
import { StateView } from '../../components/StateView'
import { VersionDetail } from './VersionDetail'
import { VersionList } from './VersionList'

export function ModelsView() {
  const { useCase = '', version: requested } = useParams()
  const versions = useVersions(useCase, { poll: true })
  const list = versions.data?.versions ?? []
  const selected = list.find((v) => v.version === requested) ?? list.find((v) => v.active === true) ?? list[0]

  return (
    <StateView loading={versions.isPending} error={versions.error} empty={list.length === 0} emptyMessage="No versions yet">
      {selected && (
        <div className="models-layout">
          <VersionList useCase={useCase} versions={list} selected={selected.version} />
          <VersionDetail key={selected.model} useCase={useCase} version={selected} />
        </div>
      )}
    </StateView>
  )
}
