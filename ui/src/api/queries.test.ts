import { versionsRefetchInterval } from './queries'
import type { VersionInfo, VersionsResponse } from './types'

function version(status: string | null, evaluation: string | null): VersionInfo {
  return {
    model: 'uc:v1',
    version: 'v1',
    status,
    error: null,
    submitted_at: null,
    started_at: null,
    finished_at: null,
    evaluation: evaluation ? { status: evaluation as 'pending' } : null,
    has_artifacts: true,
    has_training_record: true,
    has_evaluation: false,
    active: null,
    loaded: null,
  }
}
const resp = (...versions: VersionInfo[]): VersionsResponse => ({ use_case: 'uc', versions })

describe('versionsRefetchInterval', () => {
  it('polls while training is queued or training', () => {
    expect(versionsRefetchInterval(resp(version('queued', null)), true)).toBe(3000)
    expect(versionsRefetchInterval(resp(version('training', null)), true)).toBe(3000)
  })
  it('polls while evaluation is pending or running', () => {
    expect(versionsRefetchInterval(resp(version('succeeded', 'pending')), true)).toBe(3000)
    expect(versionsRefetchInterval(resp(version('succeeded', 'running')), true)).toBe(3000)
  })
  it('stops when everything is finished', () => {
    const done = resp(version('succeeded', 'succeeded'), version('failed', 'skipped'), version(null, null))
    expect(versionsRefetchInterval(done, true)).toBe(false)
    expect(versionsRefetchInterval(undefined, true)).toBe(false)
  })
  it('never polls when poll is false', () => {
    expect(versionsRefetchInterval(resp(version('training', 'pending')), false)).toBe(false)
  })
})
