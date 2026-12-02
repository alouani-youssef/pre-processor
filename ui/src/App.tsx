import { Navigate, Route, Routes } from 'react-router-dom'
import { DataView } from './features/data/DataView'
import { ConfigView } from './features/config/ConfigView'
import { Placeholder } from './features/use-case/Placeholder'
import { UseCaseShell } from './features/use-case/UseCaseShell'
import { UseCaseList } from './features/use-cases/UseCaseList'

export function App() {
  return (
    <Routes>
      <Route path="/" element={<UseCaseList />} />
      <Route path="/:useCase" element={<UseCaseShell />}>
        <Route index element={<Navigate to="data" replace />} />
        <Route path="data" element={<DataView />} />
        <Route path="config" element={<ConfigView />} />
        <Route path="models/:version?" element={<Placeholder title="Models" />} />
      </Route>
    </Routes>
  )
}
