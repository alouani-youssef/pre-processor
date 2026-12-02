// TypeScript mirrors of the Pydantic response models in src/app/api/schemas.py.

export interface UseCaseInfo {
  name: string
  valid: boolean
  error?: string | null
  error_message?: string | null
  ontology_version?: number | null
  languages: string[]
  datasets: Record<string, Record<string, boolean>>
  trainable_languages: string[]
  /** `<use_case>:<version>` references */
  models: string[]
}

export interface UseCasesResponse {
  use_cases: UseCaseInfo[]
}

export interface ModelInfo {
  model: string
  use_case: string
  version: string
  active: boolean
  loaded: boolean
}

export interface ModelsResponse {
  models: ModelInfo[]
}

export interface OntologyIntent {
  name: string
  description?: string
  [key: string]: unknown
}

export interface OntologyEntity {
  name: string
  type: string
  description?: string
  extractor_hint?: string
  constraints?: Record<string, unknown>
  allowed_values?: string[]
  aliases?: Record<string, Record<string, string>>
  [key: string]: unknown
}

export interface OntologyLabel {
  name: string
  description?: string
  allowed_values: string[]
  groups?: Record<string, string[]>
  [key: string]: unknown
}

export interface OntologySlot {
  name: string
  accepted_entities?: string[]
  accepted_labels?: string[]
  required?: boolean
  accepts_roles?: string[]
  constraints?: Record<string, unknown>
  [key: string]: unknown
}

export interface Ontology {
  name?: string
  version: number
  languages: string[]
  thresholds: Record<string, number>
  intents: OntologyIntent[]
  entities: OntologyEntity[]
  labels: OntologyLabel[]
  /** slots per intent name */
  slots: Record<string, OntologySlot[]>
  [key: string]: unknown
}

export interface UseCaseDetailResponse {
  name: string
  ontology_version: number
  revision: string
  ontology: Ontology
  datasets: Record<string, Record<string, boolean>>
}

export interface StudioSpan {
  type: string
  value: string
  /** Python code-point offsets, not UTF-16 */
  start: number
  end: number
  normalized?: unknown
  role?: string | null
  invalid?: boolean
}

export interface StudioLabel {
  type: string
  value: string
  normalized?: unknown
}

export interface StudioExample {
  id: string
  text: string
  intent: string
  spans: StudioSpan[]
  labels: StudioLabel[]
}

export interface StudioIssue {
  severity: 'error' | 'warning'
  code: string
  example_id: string | null
  message: string
}

export interface StudioPageExample extends StudioExample {
  issues: StudioIssue[]
}

/** Example counts per value, each over every filter except its own dimension. */
export interface DatasetFacets {
  intents: Record<string, number>
  entities: Record<string, number>
  roles: Record<string, number>
  labels: Record<string, number>
  issues: { any: number; error: number; warning: number }
}

export interface DatasetQuery {
  q?: string
  intent?: string
  entity?: string
  role?: string
  label?: string
  issues?: 'any' | 'error' | 'warning'
  offset: number
  limit: number
}

/** One page of a dataset file (`GET /v1/use-cases/{name}/datasets/{lang}/{split}`). */
export interface DatasetResponse {
  use_case: string
  language: string
  split: 'train' | 'eval'
  header: Record<string, unknown>
  examples: StudioPageExample[]
  total: number
  total_all: number
  offset: number
  limit: number
  facets: DatasetFacets
  issue_totals: { error: number; warning: number }
  file_issues: StudioIssue[]
  revision: string
}

export interface EvaluationStatus {
  status: 'pending' | 'running' | 'succeeded' | 'failed' | 'skipped'
  error?: string | null
  started_at?: string | null
  finished_at?: string | null
}

export interface VersionInfo {
  model: string
  version: string
  status: string | null
  error: string | null
  submitted_at: string | null
  started_at: string | null
  finished_at: string | null
  evaluation: EvaluationStatus | null
  has_artifacts: boolean
  has_training_record: boolean
  has_evaluation: boolean
  active: boolean | null
  loaded: boolean | null
}

export interface VersionsResponse {
  use_case: string
  versions: VersionInfo[]
}

export interface TrainingStatusResponse {
  model: string
  use_case: string
  version: string
  status: 'queued' | 'training' | 'succeeded' | 'failed'
  languages: string[]
  training_fingerprint: string | null
  submitted_at: string | null
  started_at: string | null
  finished_at: string | null
  error: string | null
  evaluation: EvaluationStatus
}

/** GET /v1/models/{model}/training: the raw training.json */
export interface TrainingRecord {
  model_version: string
  use_case: string
  ontology_version: number
  languages: string[]
  training_fingerprint: string
  input_checksums: Record<string, string>
  created_at: string
  [key: string]: unknown
}

export interface PerClassMetrics {
  precision: number
  recall: number
  f1?: number
  support: number
}

export interface IntentSweepPoint {
  threshold: number
  accuracy: number
  macro_f1: number
  none_rejection: number
  false_rejection: number
}

export interface IntentMetrics {
  threshold?: number
  argmax?: { accuracy?: number; macro_f1?: number }
  thresholded?: { accuracy?: number; macro_f1?: number }
  none_rejection?: number
  false_rejection?: number
  sweep?: IntentSweepPoint[]
  per_intent?: Record<string, Partial<PerClassMetrics>>
  [key: string]: unknown
}

export interface SlotSpanMetrics {
  per_slot?: Record<string, Partial<PerClassMetrics>>
  micro?: { precision?: number; recall?: number; f1?: number }
  [key: string]: unknown
}

export interface SlotValueCounts {
  correct?: number
  wrong?: number
  not_filled?: number
  total?: number
}

export interface SlotValueMetrics {
  accuracy?: number
  per_slot?: Record<string, SlotValueCounts>
  states?: Record<string, number>
  [key: string]: unknown
}

export interface CalibrationReport {
  intent_threshold?: { best_threshold?: number }
  slot_threshold?: { best_threshold?: number }
  [key: string]: unknown
}

export interface LanguageEvaluation {
  language?: string
  examples?: number
  intent?: IntentMetrics
  intent_base?: IntentMetrics
  slots_span?: SlotSpanMetrics
  slots_value?: SlotValueMetrics
  /** per-label metrics; shape depends on the ontology labels */
  labels?: Record<string, unknown>
  calibration?: CalibrationReport
  [key: string]: unknown
}

export interface EvaluationReport {
  use_case: string
  ontology_version: number
  languages: Record<string, LanguageEvaluation>
  recommended_thresholds?: Record<string, number>
  [key: string]: unknown
}

/** Training-time metrics (classifiers/<lang>/metrics.json, slots/<lang>/metrics.json) */
export interface IntentTrainingMetrics extends IntentMetrics {
  train_examples?: number
  eval_examples?: number
}

export interface SlotTrainingMetrics {
  train_examples?: number
  dev_examples?: number
  eval_examples?: number
  epochs_run?: number
  eval?: { per_slot?: Record<string, Partial<PerClassMetrics>>; micro?: Record<string, number> }
  [key: string]: unknown
}

export interface ClassifierTrainingMetrics {
  intent?: IntentTrainingMetrics
  [key: string]: unknown
}

export interface ModelMetricsResponse {
  model: string
  evaluation: EvaluationReport | null
  evaluated_at: string | null
  training: {
    classifiers?: Record<string, ClassifierTrainingMetrics>
    slots?: Record<string, SlotTrainingMetrics>
  }
}
