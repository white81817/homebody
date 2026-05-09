import React, { useCallback, useRef, useState } from 'react'
import { Upload, X, Sparkles, AlertTriangle, Check, Loader2 } from 'lucide-react'
import { clsx } from 'clsx'
import { floorplanAiApi } from '@/lib/api'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import type { AIFloorPlanResult } from '@/lib/api'
import type { Wall, Opening } from '@/types/floorplan'

function generateId() {
  return Math.random().toString(36).slice(2, 10)
}

interface AIImportModalProps {
  onClose: () => void
}

type Step = 'upload' | 'analyzing' | 'preview' | 'error'

export default function AIImportModal({ onClose }: AIImportModalProps) {
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [step, setStep] = useState<Step>('upload')
  const [dragOver, setDragOver] = useState(false)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [result, setResult] = useState<AIFloorPlanResult | null>(null)
  const [error, setError] = useState<string>('')

  const { loadPlan, plan } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()

  const processFile = useCallback(async (file: File) => {
    if (!file.type.startsWith('image/')) {
      setError('請上傳 JPG、PNG 或 WebP 圖片')
      setStep('error')
      return
    }
    setPreviewUrl(URL.createObjectURL(file))
    setStep('analyzing')
    try {
      const data = await floorplanAiApi.analyze(file)
      setResult(data)
      setStep('preview')
    } catch (err: unknown) {
      const msg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail
        ?? (err instanceof Error ? err.message : '辨識失敗，請重試')
      setError(msg)
      setStep('error')
    }
  }, [])

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    setDragOver(false)
    const file = e.dataTransfer.files[0]
    if (file) processFile(file)
  }, [processFile])

  const handleFileChange = useCallback((e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (file) processFile(file)
  }, [processFile])

  const handleApply = useCallback(() => {
    if (!result) return
    pushSnapshot(plan)

    // Convert AI result to floorplan walls + openings
    const newWalls: Wall[] = result.walls.map((w) => ({
      id: generateId(),
      start: w.start,
      end: w.end,
      thickness: w.thickness ?? 15,
      height: 250,
      materialId: null,
    }))

    const newOpenings: Opening[] = result.openings
      .filter((o) => o.wall_index < newWalls.length)
      .map((o) => {
        const wall = newWalls[o.wall_index]
        const halfWidth = o.type === 'door' ? 45 : 60
        return {
          id: generateId(),
          wallId: wall.id,
          type: o.type as 'door' | 'window' | 'archway',
          position: Math.max(0.05, Math.min(0.95, o.position)),
          width: halfWidth * 2,
          height: o.type === 'door' ? 210 : 120,
          sillHeight: o.type === 'window' ? 90 : 0,
          modelId: null,
        }
      })

    loadPlan({
      ...plan,
      walls: newWalls,
      openings: newOpenings,
      furniture: [],
      rooms: [],
    })
    onClose()
  }, [result, plan, loadPlan, pushSnapshot, onClose])

  const confidenceColor = result?.confidence === 'high'
    ? 'text-green-600' : result?.confidence === 'medium'
    ? 'text-amber-600' : 'text-red-500'

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm">
      <div className="relative w-full max-w-lg mx-4 bg-white rounded-2xl shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
          <div className="flex items-center gap-2">
            <Sparkles size={18} className="text-indigo-500" />
            <h2 className="text-sm font-semibold text-gray-900">AI 平面圖辨識</h2>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-gray-400 hover:bg-gray-100 transition-colors"
          >
            <X size={16} />
          </button>
        </div>

        <div className="p-5">
          {/* Upload step */}
          {step === 'upload' && (
            <div>
              <p className="text-xs text-gray-500 mb-4">
                上傳平面圖照片或截圖，AI 會自動辨識牆壁、門窗位置並轉換成可編輯的平面圖。
              </p>
              <div
                onDrop={handleDrop}
                onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
                onDragLeave={() => setDragOver(false)}
                onClick={() => fileInputRef.current?.click()}
                className={clsx(
                  'flex flex-col items-center justify-center gap-3 h-44 rounded-xl border-2 border-dashed cursor-pointer transition-colors',
                  dragOver
                    ? 'border-indigo-400 bg-indigo-50'
                    : 'border-gray-200 bg-gray-50 hover:border-indigo-300 hover:bg-indigo-50/40',
                )}
              >
                <Upload size={28} className={dragOver ? 'text-indigo-500' : 'text-gray-400'} />
                <div className="text-center">
                  <p className="text-sm font-medium text-gray-700">拖放圖片或點擊選擇</p>
                  <p className="text-xs text-gray-400 mt-0.5">JPG、PNG、WebP，最大 10 MB</p>
                </div>
              </div>
              <input
                ref={fileInputRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="hidden"
                onChange={handleFileChange}
              />
            </div>
          )}

          {/* Analyzing step */}
          {step === 'analyzing' && (
            <div className="flex flex-col items-center gap-4 py-8">
              {previewUrl && (
                <img
                  src={previewUrl}
                  alt="Preview"
                  className="w-32 h-32 object-contain rounded-lg border border-gray-200"
                />
              )}
              <div className="flex items-center gap-2 text-indigo-600">
                <Loader2 size={18} className="animate-spin" />
                <span className="text-sm font-medium">AI 辨識中，請稍候…</span>
              </div>
              <p className="text-xs text-gray-400">Claude 正在分析平面圖的牆壁與開口</p>
            </div>
          )}

          {/* Preview step */}
          {step === 'preview' && result && (
            <div className="space-y-4">
              {previewUrl && (
                <img
                  src={previewUrl}
                  alt="Uploaded floor plan"
                  className="w-full h-40 object-contain rounded-lg border border-gray-100 bg-gray-50"
                />
              )}
              <div className="grid grid-cols-3 gap-2 text-center">
                <div className="bg-indigo-50 rounded-lg p-2.5">
                  <p className="text-lg font-bold text-indigo-700">{result.walls.length}</p>
                  <p className="text-[10px] text-indigo-500">牆壁</p>
                </div>
                <div className="bg-purple-50 rounded-lg p-2.5">
                  <p className="text-lg font-bold text-purple-700">{result.openings.length}</p>
                  <p className="text-[10px] text-purple-500">門窗</p>
                </div>
                <div className="bg-amber-50 rounded-lg p-2.5">
                  <p className="text-lg font-bold text-amber-700">{result.furniture.length}</p>
                  <p className="text-[10px] text-amber-500">家具</p>
                </div>
              </div>
              <div className="flex items-center justify-between text-xs bg-gray-50 rounded-lg px-3 py-2">
                <span className="text-gray-500">辨識信心</span>
                <span className={clsx('font-semibold capitalize', confidenceColor)}>
                  {result.confidence === 'high' ? '高' : result.confidence === 'medium' ? '中' : '低'}
                </span>
              </div>
              {result.scale_note && (
                <p className="text-[10px] text-gray-400 text-center">{result.scale_note}</p>
              )}
              <p className="text-xs text-amber-600 bg-amber-50 rounded-lg px-3 py-2">
                ⚠️ 套用後將覆蓋目前平面圖的牆壁與開口，但可使用 Ctrl+Z 復原。
              </p>
            </div>
          )}

          {/* Error step */}
          {step === 'error' && (
            <div className="flex flex-col items-center gap-3 py-6">
              <div className="w-12 h-12 rounded-full bg-red-50 flex items-center justify-center">
                <AlertTriangle size={22} className="text-red-500" />
              </div>
              <p className="text-sm font-medium text-gray-800">辨識失敗</p>
              <p className="text-xs text-gray-500 text-center max-w-xs">{error}</p>
              <button
                onClick={() => { setStep('upload'); setError(''); setPreviewUrl(null) }}
                className="mt-2 text-xs text-indigo-600 hover:underline"
              >
                重新嘗試
              </button>
            </div>
          )}
        </div>

        {/* Footer */}
        {(step === 'preview' || step === 'upload') && (
          <div className="flex items-center justify-end gap-2 px-5 py-3 border-t border-gray-100 bg-gray-50">
            <button
              onClick={onClose}
              className="px-3 py-1.5 text-xs font-medium text-gray-600 hover:bg-gray-200 rounded-lg transition-colors"
            >
              取消
            </button>
            {step === 'preview' && (
              <button
                onClick={handleApply}
                className="flex items-center gap-1.5 px-4 py-1.5 bg-indigo-600 text-white text-xs font-medium rounded-lg hover:bg-indigo-700 transition-colors"
              >
                <Check size={13} />
                套用至平面圖
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
