import React, { useRef, useState } from 'react'
import { Upload, X, Sparkles, CheckCircle, AlertCircle } from 'lucide-react'
import { useUIStore } from '@/store/uiStore'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useHistoryStore } from '@/store/historyStore'
import { floorplanAiApi, type AIFloorPlanResult } from '@/lib/api'

type AiState =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'done'; result: AIFloorPlanResult }
  | { status: 'error'; message: string }

export function BackgroundImagePanel() {
  const { backgroundImage, setBackgroundImage, updateBackgroundImage } = useUIStore()
  const { addWall } = useFloorPlanStore()
  const { pushSnapshot } = useHistoryStore()
  const fileRef = useRef<HTMLInputElement>(null)
  const aiFileRef = useRef<HTMLInputElement>(null)
  const [aiFile, setAiFile] = useState<File | null>(null)
  const [aiState, setAiState] = useState<AiState>({ status: 'idle' })

  const handleFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const url = URL.createObjectURL(file)
    setBackgroundImage({ url, opacity: 0.4, scale: 0.1, offsetX: 0, offsetY: 0 })
    e.target.value = ''
  }

  const handleRemove = () => {
    if (backgroundImage) URL.revokeObjectURL(backgroundImage.url)
    setBackgroundImage(null)
  }

  const handleAiFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    setAiFile(file)
    setAiState({ status: 'idle' })
    e.target.value = ''
  }

  const handleAnalyze = async () => {
    if (!aiFile) return
    setAiState({ status: 'loading' })
    try {
      const result = await floorplanAiApi.analyze(aiFile)
      setAiState({ status: 'done', result })
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '辨識失敗，請稍後再試'
      setAiState({ status: 'error', message: msg })
    }
  }

  const handleApply = () => {
    if (aiState.status !== 'done') return
    const { walls } = aiState.result
    if (walls.length === 0) return
    pushSnapshot(useFloorPlanStore.getState().plan)
    for (const w of walls) {
      addWall(w.start, w.end)
    }
    setAiState({ status: 'idle' })
    setAiFile(null)
  }

  const confidenceColor = (c: string) =>
    c === 'high' ? 'text-green-600' : c === 'medium' ? 'text-yellow-600' : 'text-red-500'

  return (
    <div className="flex flex-col gap-4 p-3">
      {/* ── Background reference image ─────────────────────── */}
      <div className="flex flex-col gap-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold text-gray-600">底圖（平面圖參考）</span>
          {backgroundImage && (
            <button
              onClick={handleRemove}
              className="flex items-center gap-1 text-xs text-red-500 hover:text-red-700"
            >
              <X size={12} /> 移除
            </button>
          )}
        </div>

        {!backgroundImage ? (
          <>
            <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={handleFile} />
            <button
              onClick={() => fileRef.current?.click()}
              className="flex items-center justify-center gap-2 rounded-lg border-2 border-dashed border-gray-300 py-4 text-sm text-gray-500 hover:border-indigo-400 hover:text-indigo-600 transition-colors"
            >
              <Upload size={16} />
              點擊匯入底圖
            </button>
            <p className="text-xs text-gray-400 text-center">支援 JPG、PNG、GIF</p>
          </>
        ) : (
          <div className="space-y-3">
            <img
              src={backgroundImage.url}
              alt="底圖預覽"
              className="w-full rounded-lg border border-gray-200 object-contain max-h-32"
            />

            <div className="space-y-2">
              <label className="flex items-center justify-between text-xs text-gray-600">
                <span>透明度</span>
                <span className="font-mono">{Math.round(backgroundImage.opacity * 100)}%</span>
              </label>
              <input
                type="range" min={0.05} max={1} step={0.05}
                value={backgroundImage.opacity}
                onChange={(e) => updateBackgroundImage({ opacity: parseFloat(e.target.value) })}
                className="w-full accent-indigo-600"
              />
            </div>

            <div className="space-y-2">
              <label className="flex items-center justify-between text-xs text-gray-600">
                <span>縮放（cm/pixel）</span>
                <span className="font-mono">{backgroundImage.scale.toFixed(3)}</span>
              </label>
              <input
                type="range" min={0.01} max={1} step={0.005}
                value={backgroundImage.scale}
                onChange={(e) => updateBackgroundImage({ scale: parseFloat(e.target.value) })}
                className="w-full accent-indigo-600"
              />
            </div>

            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs text-gray-500">偏移 X (cm)</label>
                <input
                  type="number" step={10}
                  value={backgroundImage.offsetX}
                  onChange={(e) => updateBackgroundImage({ offsetX: parseFloat(e.target.value) || 0 })}
                  className="w-full rounded border border-gray-300 px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
              </div>
              <div>
                <label className="text-xs text-gray-500">偏移 Y (cm)</label>
                <input
                  type="number" step={10}
                  value={backgroundImage.offsetY}
                  onChange={(e) => updateBackgroundImage({ offsetY: parseFloat(e.target.value) || 0 })}
                  className="w-full rounded border border-gray-300 px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-indigo-400"
                />
              </div>
            </div>

            <p className="text-xs text-gray-400">
              提示：調整縮放使圖片尺寸與牆壁長度吻合，再拖動偏移對齊位置。
            </p>
          </div>
        )}
      </div>

      {/* ── AI recognition ─────────────────────────────────── */}
      <div className="border-t border-gray-100 pt-3 flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <Sparkles size={13} className="text-indigo-500" />
          <span className="text-xs font-semibold text-gray-600">AI 辨識平面圖</span>
        </div>
        <p className="text-xs text-gray-400 leading-relaxed">
          上傳平面圖照片，讓 AI 自動偵測牆壁、門窗並匯入編輯器。
        </p>

        <input ref={aiFileRef} type="file" accept="image/*" className="hidden" onChange={handleAiFile} />

        {!aiFile ? (
          <button
            onClick={() => aiFileRef.current?.click()}
            className="flex items-center justify-center gap-2 rounded-lg border-2 border-dashed border-indigo-200 py-3 text-sm text-indigo-500 hover:border-indigo-400 hover:bg-indigo-50 transition-colors"
          >
            <Upload size={15} />
            選取平面圖圖片
          </button>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs text-gray-600 truncate max-w-[120px]">{aiFile.name}</span>
              <button
                onClick={() => { setAiFile(null); setAiState({ status: 'idle' }) }}
                className="text-gray-400 hover:text-red-500"
              >
                <X size={13} />
              </button>
            </div>

            {aiState.status === 'idle' && (
              <button
                onClick={handleAnalyze}
                className="w-full flex items-center justify-center gap-2 rounded-lg bg-indigo-600 py-2 text-xs font-semibold text-white hover:bg-indigo-700 transition-colors"
              >
                <Sparkles size={13} />
                開始辨識
              </button>
            )}

            {aiState.status === 'loading' && (
              <div className="flex items-center justify-center gap-2 rounded-lg bg-indigo-50 py-2 text-xs text-indigo-600">
                <div className="h-3 w-3 animate-spin rounded-full border-2 border-indigo-600 border-t-transparent" />
                AI 辨識中，請稍候…
              </div>
            )}

            {aiState.status === 'error' && (
              <div className="flex items-start gap-2 rounded-lg bg-red-50 p-2 text-xs text-red-600">
                <AlertCircle size={13} className="mt-0.5 shrink-0" />
                <span>{aiState.message}</span>
              </div>
            )}

            {aiState.status === 'done' && (
              <div className="space-y-2">
                <div className="flex items-start gap-2 rounded-lg bg-green-50 p-2 text-xs text-green-700">
                  <CheckCircle size={13} className="mt-0.5 shrink-0" />
                  <div>
                    <div>
                      偵測到 <strong>{aiState.result.walls.length}</strong> 面牆
                      、<strong>{aiState.result.openings.length}</strong> 個開口
                      、<strong>{aiState.result.furniture.length}</strong> 件家具
                    </div>
                    <div className={`mt-0.5 ${confidenceColor(aiState.result.confidence)}`}>
                      信心度：{aiState.result.confidence === 'high' ? '高' : aiState.result.confidence === 'medium' ? '中' : '低'}
                    </div>
                    {aiState.result.scale_note && (
                      <div className="mt-0.5 text-gray-500">{aiState.result.scale_note}</div>
                    )}
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <button
                    onClick={handleApply}
                    className="rounded-lg bg-green-600 py-1.5 text-xs font-semibold text-white hover:bg-green-700 transition-colors"
                  >
                    套用牆壁
                  </button>
                  <button
                    onClick={() => { setAiState({ status: 'idle' }); setAiFile(null) }}
                    className="rounded-lg border border-gray-300 py-1.5 text-xs text-gray-600 hover:bg-gray-50 transition-colors"
                  >
                    捨棄
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
