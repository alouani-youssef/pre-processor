import { useEffect } from 'react'
import { keepPreviousData, useQuery, useQueryClient } from '@tanstack/react-query'
import { getJson } from './client'
import type {
  DatasetQuery,
  DatasetResponse,
  ModelMetricsResponse,
  ModelsResponse,
  TrainingRecord,
  TrainingStatusResponse,
  UseCaseDetailResponse,
  UseCasesResponse,
  VersionsResponse,
} from './types'

const enc = encodeURIComponent

export function useUseCases() {
  return useQuery({
    queryKey: ['use-cases'],
    queryFn: () => getJson<UseCasesResponse>('/v1/use-cases'),
  })
}

export function useModels() {
  return useQuery({
    queryKey: ['models'],
    queryFn: () => getJson<ModelsResponse>('/v1/models'),
    retry: false,
  })
}

export function useOntology(name: string) {
  return useQuery({
    queryKey: ['use-case', name],
    queryFn: () => getJson<UseCaseDetailResponse>(`/v1/use-cases/${enc(name)}`),
  })
}

function datasetUrl(name: string, lang: string, split: string, query: DatasetQuery): string {
  const params = new URLSearchParams({ offset: String(query.offset), limit: String(query.limit) })
  for (const key of ['q', 'intent', 'entity', 'role', 'label', 'issues'] as const) {
    const value = query[key]
    if (value) params.set(key, value)
  }
  return `/v1/use-cases/${enc(name)}/datasets/${enc(lang)}/${enc(split)}?${params}`
}

function datasetOptions(name: string, lang: string, split: string, query: DatasetQuery) {
  return {
    queryKey: ['dataset', name, lang, split, query] as const,
    queryFn: () => getJson<DatasetResponse>(datasetUrl(name, lang, split, query)),
  }
}

/** One page of a dataset; keeps the previous page on screen and prefetches the next. */
export function useDatasetPage(name: string, lang: string, split: string, query: DatasetQuery) {
  const client = useQueryClient()
  const result = useQuery({
    ...datasetOptions(name, lang, split, query),
    enabled: lang !== '',
    placeholderData: keepPreviousData,
  })
  const total = result.isPlaceholderData ? undefined : result.data?.total
  useEffect(() => {
    if (total === undefined || query.offset + query.limit >= total) return
    void client.prefetchQuery(datasetOptions(name, lang, split, { ...query, offset: query.offset + query.limit }))
  }, [client, name, lang, split, query, total])
  return result
}

const ACTIVE_TRAINING = new Set(['queued', 'training'])
const ACTIVE_EVALUATION = new Set(['pending', 'running'])
const POLL_MS = 3000

/** Poll interval for the versions list: 3000 while any job is unfinished, else false. */
export function versionsRefetchInterval(data: VersionsResponse | undefined, poll: boolean): number | false {
  if (!poll) return false
  const busy = (data?.versions ?? []).some(
    (v) =>
      (v.status != null && ACTIVE_TRAINING.has(v.status)) ||
      (v.evaluation?.status != null && ACTIVE_EVALUATION.has(v.evaluation.status)),
  )
  return busy ? POLL_MS : false
}

export function useVersions(name: string, { poll }: { poll: boolean }) {
  return useQuery({
    queryKey: ['versions', name],
    queryFn: () => getJson<VersionsResponse>(`/v1/use-cases/${enc(name)}/versions`),
    refetchInterval: (query) => versionsRefetchInterval(query.state.data, poll),
  })
}

export function useTrainingRecord(model: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: ['training-record', model],
    queryFn: () => getJson<TrainingRecord>(`/v1/models/${enc(model)}/training`),
  })
}

export function useMetrics(model: string, enabled: boolean, evaluated = false) {
  return useQuery({
    queryKey: ['metrics', model, evaluated],
    queryFn: () => getJson<ModelMetricsResponse>(`/v1/metrics?model=${enc(model)}`),
    enabled,
  })
}

export function useJobStatus(model: string) {
  return useQuery({
    queryKey: ['job-status', model],
    queryFn: () => getJson<TrainingStatusResponse>(`/v1/training/${enc(model)}`),
  })
}
