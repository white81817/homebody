import { Download, AlertCircle, Clock, ImageOff } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import { zhTW } from 'date-fns/locale'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'
import type { RenderJobRead, RenderJobStatus } from '@/types/api'
import { Badge } from '@/components/ui/Badge'
import type { BadgeVariant } from '@/components/ui/Badge'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// ── Status helpers ─────────────────────────────────────────────────────────────

const STATUS_LABEL: Record<RenderJobStatus, string> = {
  pending: '等待中',
  queued: '排隊中',
  processing: '處理中',
  completed: '完成',
  failed: '失敗',
  cancelled: '已取消',
}

const STATUS_BADGE: Record<RenderJobStatus, BadgeVariant> = {
  pending: 'gray',
  queued: 'gray',
  processing: 'blue',
  completed: 'green',
  failed: 'red',
  cancelled: 'gray',
}

function isInProgress(status: RenderJobStatus) {
  return status === 'pending' || status === 'queued' || status === 'processing'
}

// ── Component ─────────────────────────────────────────────────────────────────

export interface RenderJobCardProps {
  job: RenderJobRead
}

export function RenderJobCard({ job }: RenderJobCardProps) {
  const createdAgo = formatDistanceToNow(new Date(job.created_at), {
    addSuffix: true,
    locale: zhTW,
  })

  const inProgress = isInProgress(job.status)

  const handleDownload = () => {
    if (!job.result_url) return
    const a = document.createElement('a')
    a.href = job.result_url
    a.download = `render-${job.id.slice(0, 8)}.png`
    a.rel = 'noopener noreferrer'
    a.click()
  }

  return (
    <div
      className={cn(
        'overflow-hidden rounded-lg border bg-white shadow-sm transition-shadow hover:shadow-md',
        job.status === 'failed' ? 'border-red-200' : 'border-gray-200',
      )}
    >
      {/* Thumbnail / preview area */}
      <div className="relative aspect-video w-full overflow-hidden bg-gray-100">
        {job.status === 'completed' && job.result_url ? (
          <img
            src={job.result_url}
            alt={`渲染 ${job.id.slice(0, 8)}`}
            className="h-full w-full object-cover"
          />
        ) : job.status === 'failed' ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-red-400">
            <AlertCircle className="h-8 w-8" />
            <p className="text-xs text-red-500">渲染失敗</p>
          </div>
        ) : inProgress ? (
          <div className="flex h-full flex-col items-center justify-center gap-3">
            {/* Animated shimmer */}
            <div className="relative h-full w-full">
              <div className="absolute inset-0 animate-pulse bg-gradient-to-r from-gray-200 via-gray-100 to-gray-200 bg-[length:200%_100%]" />
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-2">
                <div className="flex gap-1">
                  {[0, 1, 2].map((i) => (
                    <div
                      key={i}
                      className="h-2 w-2 rounded-full bg-indigo-400"
                      style={{
                        animation: `bounce 1.2s ease-in-out ${i * 0.2}s infinite`,
                      }}
                    />
                  ))}
                </div>
                <p className="text-xs text-gray-500">
                  {STATUS_LABEL[job.status]}
                  {job.progress > 0 ? ` ${job.progress}%` : ''}
                </p>
              </div>
            </div>
          </div>
        ) : (
          <div className="flex h-full items-center justify-center text-gray-300">
            <ImageOff className="h-8 w-8" />
          </div>
        )}

        {/* Progress bar for processing */}
        {job.status === 'processing' && job.progress > 0 && (
          <div className="absolute bottom-0 left-0 h-1 w-full bg-gray-200">
            <div
              className="h-full bg-indigo-500 transition-all duration-500"
              style={{ width: `${job.progress}%` }}
            />
          </div>
        )}
      </div>

      {/* Info row */}
      <div className="flex items-center justify-between gap-2 px-3 py-2">
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex items-center gap-1.5">
            <Badge variant={STATUS_BADGE[job.status]}>
              {STATUS_LABEL[job.status]}
            </Badge>
            <span className="text-xs text-gray-400">
              {job.width}×{job.height}
            </span>
          </div>
          <div className="flex items-center gap-1 text-[10px] text-gray-400">
            <Clock className="h-3 w-3 flex-shrink-0" />
            <span className="truncate">{createdAgo}</span>
          </div>
        </div>

        {/* Download button */}
        {job.status === 'completed' && job.result_url && (
          <button
            type="button"
            onClick={handleDownload}
            className={cn(
              'flex flex-shrink-0 items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1.5 text-xs font-medium text-white',
              'hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500',
              'transition-colors',
            )}
          >
            <Download className="h-3.5 w-3.5" />
            下載
          </button>
        )}

        {/* Error message */}
        {job.status === 'failed' && job.error_message && (
          <span
            className="max-w-[120px] truncate text-right text-[10px] text-red-500"
            title={job.error_message}
          >
            {job.error_message}
          </span>
        )}
      </div>
    </div>
  )
}
