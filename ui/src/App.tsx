import { lazy } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'
import { UseCaseShell } from './features/use-case/UseCaseShell'
import { UseCaseList } from './features/use-cases/UseCaseList'

const DataView = lazy(() => import('./features/data/DataView').then((m) => ({ default: m.DataView })))
const ConfigView = lazy(() => import('./features/config/ConfigView').then((m) => ({ default: m.ConfigView })))
const ModelsView = lazy(() => import('./features/models/ModelsView').then((m) => ({ default: m.ModelsView })))

export function App() {
  return (
    <Routes>
      <Route path="/" element={<UseCaseList />} />
      <Route path="/:useCase" element={<UseCaseShell />}>
        <Route index element={<Navigate to="data" replace />} />
        <Route path="data" element={<DataView />} />
        <Route path="config" element={<ConfigView />} />
        <Route path="models/:version?" element={<ModelsView />} />
      </Route>
    </Routes>
  )
}
