import { useCallback, useEffect, useRef, useState } from 'react'
import { Clapperboard, RefreshCw } from 'lucide-react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import { rendersApi } from '@/lib/api'
import type { RenderJobRead, RenderCreate } from '@/types/api'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { Button } from '@/components/ui/Button'
import { LoadingSpinner } from '@/components/ui/LoadingSpinner'
import { RenderJobCard } from './RenderJobCard'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// ── Option types ───────────────────────────────────────────────────────────────

type Resolution = '1024x768' | '2048x1536' | '3840x2880'
type Quality = 'standard' | 'high'
type Tier = 'tier1' | 'tier2'

const RESOLUTIONS: { value: Resolution; label: string }[] = [
  { value: '1024x768', label: '1024×768' },
  { value: '2048x1536', label: '2048×1536 (預設)' },
  { value: '3840x2880', label: '3840×2880' },
]

const QUALITIES: { value: Quality; label: string }[] = [
  { value: 'standard', label: '標準' },
  { value: 'high', label: '高品質' },
]

const BLENDER_CONFIGURED = false // flip to true when Blender worker is available

function parseResolution(r: Resolution): { width: number; height: number } {
  const [w, h] = r.split('x').map(Number)
  return { width: w, height: h }
}

// ── Active job statuses that require polling ───────────────────────────────────

function isActive(job: RenderJobRead) {
  return job.status === 'pending' || job.status === 'queued' || job.status === 'processing'
}

// ── Component ─────────────────────────────────────────────────────────────────

export interface RenderPanelProps {
  /** The current project ID – required to list / create renders */
  projectId: string
}

export function RenderPanel({ projectId }: RenderPanelProps) {
  // ── Form state
  const [resolution, setResolution] = useState<Resolution>('2048x1536')
  const [quality, setQuality] = useState<Quality>('standard')
  const [tier, setTier] = useState<Tier>('tier1')
  const [submitting, setSubmitting] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  // ── Jobs state
  const [jobs, setJobs] = useState<RenderJobRead[]>([])
  const [jobsLoading, setJobsLoading] = useState(false)

  const pollingRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const plan = useFloorPlanStore((s) => s.plan)

  // ── Fetch job list ─────────────────────────────────────────────────────────

  const fetchJobs = useCallback(async () => {
    try {
      const list = await rendersApi.listByProject(projectId)
      setJobs(list)
    } catch {
      // silent
    }
  }, [projectId])

  useEffect(() => {
    setJobsLoading(true)
    fetchJobs().finally(() => setJobsLoading(false))
  }, [fetchJobs])

  // ── Polling for active jobs ────────────────────────────────────────────────

  useEffect(() => {
    const hasActive = jobs.some(isActive)

    if (hasActive && !pollingRef.current) {
      pollingRef.current = setInterval(async () => {
        try {
          // Re-fetch the full job list to get fresh status + progress
          const refreshed = await rendersApi.listByProject(projectId)
          setJobs(refreshed)
        } catch {
          // ignore transient errors
        }
      }, 3000)
    } else if (!hasActive && pollingRef.current) {
      clearInterval(pollingRef.current)
      pollingRef.current = null
    }

    return () => {
      if (pollingRef.current) {
        clearInterval(pollingRef.current)
        pollingRef.current = null
      }
    }
  }, [jobs, projectId])

  // ── Submit render ──────────────────────────────────────────────────────────

  const handleStartRender = async () => {
    setSubmitting(true)
    setSubmitError(null)

    const { width, height } = parseResolution(resolution)

    // Compute a simple default camera from the floor plan bounding box
    const walls = plan.walls
    let cx = 500, cz = 500
    if (walls.length > 0) {
      const xs = walls.flatMap((w) => [w.start[0], w.end[0]])
      const ys = walls.flatMap((w) => [w.start[1], w.end[1]])
      cx = (Math.min(...xs) + Math.max(...xs)) / 2
      cz = (Math.min(...ys) + Math.max(...ys)) / 2
    }

    const payload: RenderCreate = {
      project_id: projectId,
      camera_position: [cx / 100, 3, cz / 100 + 4],
      camera_target: [cx / 100, 0, cz / 100],
      width,
      height,
      quality,
    }

    try {
      const newJob = await rendersApi.create(payload)
      setJobs((prev) => [newJob, ...prev])
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : '建立渲染失敗，請稍後再試')
    } finally {
      setSubmitting(false)
    }
  }

  // ── Render ─────────────────────────────────────────────────────────────────

  return (
    <div className="flex h-full flex-col gap-0 bg-white">
      {/* ─── New Render Section ─── */}
      <section className="border-b border-gray-200 p-4">
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-800">
          <Clapperboard className="h-4 w-4 text-indigo-500" />
          新增渲染
        </h3>

        <div className="flex flex-col gap-3">
          {/* Resolution */}
          <div className="flex flex-col gap-1">
            <label className="text-xs font-medium text-gray-600">解析度</label>
            <div className="flex flex-col gap-1">
              {RESOLUTIONS.map((r) => (
                <label
                  key={r.value}
                  className={cn(
                    'flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm transition-colors',
                    resolution === r.value
                      ? 'border-indigo-400 bg-indigo-50 text-indigo-700'
                      : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50',
                  )}
                >
                  <input
                    type="radio"
                    name="resolution"
                    value={r.value}
                    checked={resolution === r.value}
                    onChange={() => setResolution(r.value)}
                    className="accent-indigo-600"
                  />
                  {r.label}
                </label>
              ))}
            </div>
          </div>

          {/* Quality */}
          <div className="flex flex-col gap-1">
            <label className="text-xs font-medium text-gray-600">品質</label>
            <div className="flex gap-2">
              {QUALITIES.map((q) => (
                <label
                  key={q.value}
                  className={cn(
                    'flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-md border py-1.5 text-sm transition-colors',
                    quality === q.value
                      ? 'border-indigo-400 bg-indigo-50 text-indigo-700'
                      : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50',
                  )}
                >
                  <input
                    type="radio"
                    name="quality"
                    value={q.value}
                    checked={quality === q.value}
                    onChange={() => setQuality(q.value)}
                    className="accent-indigo-600"
                  />
                  {q.label}
                </label>
              ))}
            </div>
          </div>

          {/* Tier */}
          <div className="flex flex-col gap-1">
            <label className="text-xs font-medium text-gray-600">渲染引擎</label>
            <div className="flex flex-col gap-1">
              {/* Tier 1 */}
              <label
                className={cn(
                  'flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 transition-colors',
                  tier === 'tier1'
                    ? 'border-indigo-400 bg-indigo-50'
                    : 'border-gray-200 hover:border-gray-300 hover:bg-gray-50',
                )}
              >
                <input
                  type="radio"
                  name="tier"
                  value="tier1"
                  checked={tier === 'tier1'}
                  onChange={() => setTier('tier1')}
                  className="mt-0.5 accent-indigo-600"
                />
                <div>
                  <p className="text-sm font-medium text-gray-800">Tier 1 – 快速</p>
                  <p className="text-xs text-gray-500">Three.js 渲染，約 10 秒</p>
                </div>
              </label>

              {/* Tier 2 */}
              <label
                className={cn(
                  'flex cursor-pointer items-start gap-2 rounded-md border px-3 py-2 transition-colors',
                  !BLENDER_CONFIGURED && 'cursor-not-allowed opacity-50',
                  BLENDER_CONFIGURED && tier === 'tier2'
                    ? 'border-indigo-400 bg-indigo-50'
                    : BLENDER_CONFIGURED
                    ? 'border-gray-200 hover:border-gray-300 hover:bg-gray-50'
                    : 'border-gray-200',
                )}
              >
                <input
                  type="radio"
                  name="tier"
                  value="tier2"
                  checked={tier === 'tier2'}
                  onChange={() => setTier('tier2')}
                  disabled={!BLENDER_CONFIGURED}
                  className="mt-0.5 accent-indigo-600 disabled:cursor-not-allowed"
                />
                <div>
                  <p className="text-sm font-medium text-gray-800">
                    Tier 2 – 精細
                    {!BLENDER_CONFIGURED && (
                      <span className="ml-2 rounded bg-gray-200 px-1.5 py-0.5 text-[10px] text-gray-500">
                        未設定
                      </span>
                    )}
                  </p>
                  <p className="text-xs text-gray-500">Blender Cycles，約 3 分鐘</p>
                </div>
              </label>
            </div>
          </div>

          {/* Error */}
          {submitError && (
            <p className="rounded-md bg-red-50 px-3 py-2 text-xs text-red-600">{submitError}</p>
          )}

          {/* Submit */}
          <Button
            variant="primary"
            className="w-full"
            onClick={handleStartRender}
            loading={submitting}
            disabled={submitting}
          >
            開始渲染
          </Button>
        </div>
      </section>

      {/* ─── Render History Section ─── */}
      <section className="flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between border-b border-gray-200 px-4 py-2.5">
          <h3 className="text-sm font-semibold text-gray-800">渲染紀錄</h3>
          <button
            type="button"
            onClick={() => fetchJobs()}
            className="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-600"
            title="重新整理"
          >
            <RefreshCw className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-3">
          {jobsLoading ? (
            <div className="flex h-24 items-center justify-center">
              <LoadingSpinner size="md" />
            </div>
          ) : jobs.length === 0 ? (
            <div className="flex h-24 flex-col items-center justify-center gap-2 text-gray-400">
              <p className="text-sm">尚無渲染紀錄</p>
            </div>
          ) : (
            <div className="flex flex-col gap-3">
              {jobs.map((job) => (
                <RenderJobCard key={job.id} job={job} />
              ))}
            </div>
          )}
        </div>
      </section>
    </div>
  )
}
