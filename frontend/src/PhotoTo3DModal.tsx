import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api, message, type FurnitureDetails } from './lib/api'
import { useCost, useWallet } from './Billing'
import type { CustomFurnitureItem } from './lib/plan/types.gen'

const dimensions = [
  ['widthMm', '寬'],
  ['depthMm', '深'],
  ['heightMm', '高'],
] as const
export default function PhotoTo3DModal({
  projectId,
  close,
  done,
  place,
}: {
  projectId: string
  close: () => void
  done: (item: CustomFurnitureItem) => void
  place: (item: CustomFurnitureItem) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [details, set] = useState<FurnitureDetails & { prepId: string }>()
  const [url, preview] = useState('')
  const [busy, wait] = useState(false)
  const [error, fail] = useState('')
  const [job, poll] = useState('')
  const [result, finish] = useState<CustomFurnitureItem>()
  const { token, refresh } = useWallet()
  const cost = useCost('photo3d')
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url)
    },
    [url],
  )
  useEffect(() => {
    if (!job) return
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>
    async function read() {
      try {
        const j = await api.job(projectId, job, controller.signal, token)
        if (controller.signal.aborted) return
        if (j.status === 'failed') {
          fail(j.error?.message || '模型生成失敗，請稍後再試。')
          poll('')
          refresh()
          return
        }
        if (j.status === 'succeeded' && j.result?.customFurniture) {
          finish(j.result.customFurniture)
          done(j.result.customFurniture)
          poll('')
          refresh()
          return
        }
        timer = setTimeout(read, 1500)
      } catch (e) {
        if (!controller.signal.aborted) {
          fail(message(e))
          timer = setTimeout(read, 4000)
        }
      }
    }
    void read()
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [job, projectId, token, refresh, done])
  async function upload(file: File) {
    wait(true)
    fail('')
    try {
      const { prepId, analysis: a } = await api.preparePhoto3D(projectId, file, token)
      preview(await api.photo3dPrepImageUrl(projectId, prepId))
      const { nameZh, roomGroup, category, widthMm, depthMm, heightMm, colorHex, material } = a
      set({
        prepId,
        nameZh,
        roomGroup,
        category,
        widthMm,
        depthMm,
        heightMm,
        colorHex,
        material,
      })
    } catch (e) {
      fail(message(e))
    } finally {
      wait(false)
    }
  }
  async function generate() {
    if (!details || busy) return
    wait(true)
    fail('')
    try {
      poll((await api.generatePhoto3D(projectId, details, token)).id)
    } catch (e) {
      fail(message(e))
    } finally {
      wait(false)
    }
  }
  return createPortal(
    <dialog className="photo-modal" ref={dialog} aria-label="照片轉 3D 家具" onCancel={close}>
      <button className="photo-close" onClick={close}>
        關閉
      </button>
      <small>第 {result ? 4 : job ? 3 : details ? 2 : 1} 步，共 4 步</small>
      <h2>
        {result
          ? '家具已加入我的家具'
          : job
            ? '正在生成 3D 模型'
            : details
              ? '確認家具資料'
              : '照片轉 3D 家具'}
      </h2>
      {url && <img src={url} alt="家具預覽" />}
      {result ? (
        <button
          className="photo-action"
          onClick={() => {
            close()
            place(result)
          }}
        >
          直接放入空間
        </button>
      ) : job ? (
        <div role="status">
          <progress /> <p>生成需要幾分鐘。關閉後可回到「我的家具」查看結果。</p>
        </div>
      ) : details ? (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            void generate()
          }}
        >
          <label>
            名稱
            <input
              required
              pattern=".*\S.*"
              maxLength={60}
              value={details.nameZh}
              onChange={(e) => set({ ...details, nameZh: e.target.value })}
            />
          </label>
          <div className="photo-dims">
            {dimensions.map(([k, name]) => (
              <label key={k}>
                {name}（毫米）
                <input
                  type="number"
                  required
                  min={150}
                  max={k === 'heightMm' ? 3500 : 5000}
                  value={details[k] || ''}
                  onChange={(e) => set({ ...details, [k]: Number(e.target.value) })}
                />
              </label>
            ))}
          </div>
          <p>可依商品頁尺寸修改，3D 模型會依此縮放</p>
          <label>
            空間分類
            <select
              value={details.roomGroup}
              onChange={(e) =>
                set({
                  ...details,
                  roomGroup: e.target.value as FurnitureDetails['roomGroup'],
                })
              }
            >
              {['客廳', '餐廳', '臥室', '書房', '廚房與家電', '衛浴', '玄關與收納'].map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
          {cost.notice}
          <button className="photo-action" disabled={busy || cost.blocked}>
            生成 3D 模型{cost.label}
          </button>
        </form>
      ) : (
        <>
          <p>
            請選擇主體清楚、完整入鏡的單件家具正面照。照片會送至第三方服務辨識及建模，請避免包含人物或個人資料。
          </p>
          <label>
            {busy ? '正在處理照片…' : '選擇家具照片'}
            <input
              type="file"
              disabled={busy}
              accept="image/png,image/jpeg,image/webp"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void upload(f)
                e.target.value = ''
              }}
            />
          </label>
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </dialog>,
    document.body,
  )
}
