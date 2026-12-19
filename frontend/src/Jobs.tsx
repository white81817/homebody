import { useEffect, useState } from 'react'
import { useWallet } from './Billing'
import { api, message } from './lib/api'
import type { JobResponse } from './lib/plan/types.gen'

const active = (job?: JobResponse) => job?.status === 'queued' || job?.status === 'running'

// Restore running jobs after navigation. Never resubmit a paid request to retry a status read.
export function useJob(id: string, floorplan: boolean) {
  const { refresh, token } = useWallet()
  const [job, setJob] = useState<JobResponse>()
  const [result, setResult] = useState<JobResponse>()
  const [reading, setReading] = useState(true)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    api
      .jobs(id, signal, token)
      .then((list) => {
        if (signal.aborted) return
        const jobs = list.filter((j) => floorplan ? j.kind === 'floorplan_3d' : j.kind === 'photos_3d' || j.kind === 'video_3d')
        setJob(jobs.find(active) ?? jobs[0])
        setResult(jobs.find((j) => j.status === 'succeeded'))
        setReading(false)
        setError('')
      })
      .catch((e) => {
        if (!signal.aborted) setError(message(e))
      })
    return () => controller.abort()
  }, [id, floorplan, retry, token])

  useEffect(() => {
    if (!job || !active(job)) return
    const controller = new AbortController()
    const { signal } = controller
    const timer = setTimeout(async () => {
      try {
        const next = await api.job(id, job.id, signal, token)
        if (signal.aborted) return
        setJob(next)
        if (next.status === 'succeeded') setResult(next)
        if (!active(next)) refresh()
      } catch (e) {
        if (!signal.aborted) setError(message(e))
      }
    }, 1200)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [id, job, refresh, token])

  const busy = reading || submitting || active(job)
  async function start(submit: () => Promise<JobResponse>) {
    if (busy) return
    setError('')
    setSubmitting(true)
    try {
      const created = await submit()
      setJob(created)
      if (created.status === 'succeeded') setResult(created)
    } catch (e) {
      setError(message(e))
    } finally {
      setSubmitting(false)
      refresh()
    }
  }
  const progress = reading
    ? '讀取工作中'
    : submitting
      ? '送出資料中'
      : job?.status === 'queued'
        ? '已排入佇列'
        : job?.status === 'running'
          ? '正在建立 3D 模型'
          : ''
  const failure =
    error || (!submitting && job?.status === 'failed' && (job.error?.message || '模型建立失敗，請重試。'))
  const status = failure ? (
    <p role="alert">
      {failure}
      {error && (
        <button
          onClick={() => {
            setReading(true)
            setError('')
            setRetry((n) => n + 1)
          }}
        >
          重新查詢工作
        </button>
      )}
    </p>
  ) : progress ? (
    <div className="job-progress" role="status">
      <progress /> {progress}…
    </div>
  ) : null
  return { busy, start, status, result }
}
