import { FurnitureSymbol } from './FurnitureSymbol'
import { useEffect, useRef, useState } from 'react'
import { Sparkles, X } from 'lucide-react'
import { useCost, useWallet } from './Billing'
import { api } from './lib/api'
import {
  applyLayout,
  defaultLayout,
  layoutBlock,
  layoutError,
  layoutViewBox,
} from './lib/furniture/autolayout'
import { openingJambs, pt } from './lib/plan/derive'
import type { LayoutResponse, LayoutVariant, PlanV1 } from './lib/plan/types.gen'

type Props = { plan: PlanV1; version?: number; apply: (next: PlanV1) => void }

export default function AutoLayout(props: Props) {
  const [open, setOpen] = useState(false)
  const reason = layoutBlock(props.plan)
  return (
    <>
      <span title={reason || undefined}>
        <button disabled={!!reason} aria-haspopup="dialog" onClick={() => setOpen(true)}>
          <Sparkles /> AI 自動配置
        </button>
      </span>
      {open && <LayoutDialog {...props} close={() => setOpen(false)} />}
    </>
  )
}

function Choice({
  label,
  options,
  value,
  change,
}: {
  label: string
  options: Record<string, string>
  value: string
  change: (value: string) => void
}) {
  return (
    <label>
      {label}
      <select value={value} onChange={(e) => change(e.target.value)}>
        {Object.entries(options).map(([key, name]) => (
          <option key={key} value={key}>
            {name}
          </option>
        ))}
      </select>
    </label>
  )
}

function LayoutDialog({ plan, version, apply, close }: Props & { close: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [options, set] = useState(() => defaultLayout(plan))
  const [results, show] = useState<LayoutResponse>()
  const [busy, loading] = useState(false)
  const [error, fail] = useState('')
  const { token, refresh } = useWallet()
  const cost = useCost('autolayout')
  const { needs, roomIds: ids } = options
  const roomIds = ids ?? []
  const roomNames = new Map(plan.rooms?.map((r) => [r.id, r.name]))
  useEffect(() => {
    const node = dialog.current!
    node.showModal()
    return () => node.close()
  }, [])
  async function submit() {
    if (busy || !version || !roomIds.length || cost.blocked) return
    loading(true)
    fail('')
    try {
      const result = await api.autolayout(plan.id, options, version, token)
      if (result.version !== version) fail('平面圖已變更，請重新載入後再試。')
      else if (!result.variants.length) fail('所選房間都已有家具。請改選房間或勾選取代已有家具的房間。')
      else show(result)
    } catch (e) {
      fail(layoutError(e))
    } finally {
      loading(false)
      refresh()
    }
  }
  return (
    <dialog
      className="layout-dialog"
      ref={dialog}
      aria-labelledby="layout-title"
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <div className="row layout-heading">
        <h2 id="layout-title">AI 自動配置</h2>
        <button aria-label="關閉" disabled={busy} onClick={close}>
          <X />
        </button>
      </div>
      {!results ? (
        <>
          <p>先預覽，再選擇要套用的方案。套用後仍可移動家具或一次復原。</p>
          <fieldset disabled={busy}>
            <legend>居住偏好</legend>
            <div className="layout-fields">
              <Choice
                label="家庭組成"
                value={options.household}
                options={{
                  single: '單身',
                  couple: '情侶',
                  family_kids: '有小孩家庭',
                  elderly: '長輩同住',
                }}
                change={(v) => set({ ...options, household: v as typeof options.household })}
              />
              <Choice
                label="風格"
                value={options.style}
                options={{
                  modern: '現代',
                  nordic: '北歐',
                  japanese: '日式',
                  industrial: '工業',
                  minimal: '極簡',
                }}
                change={(v) => set({ ...options, style: v as typeof options.style })}
              />
              <Choice
                label="預算"
                value={options.budgetTier!}
                options={{ low: '經濟', mid: '標準', high: '高階' }}
                change={(v) =>
                  set({
                    ...options,
                    budgetTier: v as typeof options.budgetTier,
                  })
                }
              />
              <Choice
                label="方案數"
                value={String(options.variants)}
                options={{ 1: '1 案', 2: '2 案', 3: '3 案' }}
                change={(v) => set({ ...options, variants: Number(v) })}
              />
            </div>
          </fieldset>
          <fieldset disabled={busy}>
            <legend>需求</legend>
            <div className="layout-fields">
              <Choice
                label="餐桌人數"
                value={String(needs.diningSeats)}
                options={Object.fromEntries(
                  Array.from({ length: 9 }, (_, i) => [i, i ? i + ' 人' : '不需要']),
                )}
                change={(v) =>
                  set({
                    ...options,
                    needs: { ...needs, diningSeats: Number(v) },
                  })
                }
              />
              <Choice
                label="收納量"
                value={needs.storage}
                options={{ low: '少量', normal: '一般', high: '大量' }}
                change={(v) =>
                  set({
                    ...options,
                    needs: { ...needs, storage: v as typeof needs.storage },
                  })
                }
              />
            </div>
            <div className="row">
              {(
                [
                  ['wfhDesk', '在家工作書桌'],
                  ['guestBed', '客房'],
                  ['kidsRoom', '兒童房'],
                ] as const
              ).map(([key, label]) => (
                <label key={key}>
                  <input
                    type="checkbox"
                    checked={needs[key]}
                    onChange={(e) =>
                      set({
                        ...options,
                        needs: { ...needs, [key]: e.target.checked },
                      })
                    }
                  />{' '}
                  {label}
                </label>
              ))}
            </div>
          </fieldset>
          <fieldset disabled={busy}>
            <legend>選擇房間（已選 {roomIds.length} 間，最多 50 間）</legend>
            <div className="row layout-rooms">
              {plan.rooms?.map((r) => (
                <label key={r.id}>
                  <input
                    type="checkbox"
                    checked={roomIds.includes(r.id)}
                    disabled={roomIds.length >= 50 && !roomIds.includes(r.id)}
                    onChange={(e) =>
                      set({
                        ...options,
                        roomIds: e.target.checked ? [...roomIds, r.id] : roomIds.filter((id) => id !== r.id),
                      })
                    }
                  />{' '}
                  {r.name}
                </label>
              ))}
            </div>
            <label>
              <input
                type="checkbox"
                checked={options.replaceExisting}
                onChange={(e) => set({ ...options, replaceExisting: e.target.checked })}
              />{' '}
              取代已有家具的房間
            </label>
            <p>未勾選時，會略過已有家具的房間。</p>
          </fieldset>
          {cost.notice}
          {error && <p role="alert">{error}</p>}
          {!version && <p>請等候平面圖儲存完成。如儲存失敗，請關閉視窗後重試。</p>}
          <div className="row layout-actions">
            {busy && <span role="status">正在配置家具並檢查動線…</span>}
            <button
              className="primary"
              disabled={busy || !version || !roomIds.length || cost.blocked}
              onClick={submit}
            >
              產生方案{cost.label}
            </button>
          </div>
        </>
      ) : (
        <>
          <p>
            {results.provider === 'mock' ? '離線規則配置 · ' : ''}
            綠色為新增家具，灰色為保留家具。請到現場確認尺寸與動線。
          </p>
          {results.charge?.status === 'refunded' && <p>本次已退還點數。</p>}
          {!!results.skippedRooms.length && (
            <p>
              已略過有家具的房間（
              {results.skippedRooms.map((id) => roomNames.get(id)).join('、')}）
            </p>
          )}
          <div className="layout-previews">
            {results.variants.map((v) => {
              const next = applyLayout(plan, v, options.replaceExisting)
              return (
                <article key={v.id}>
                  <h3>{v.name}</h3>
                  <Preview plan={next} variant={v} />
                  <p>{v.summary}</p>
                  {!!v.replacedIds.length && <strong>將取代 {v.replacedIds.length} 件原有家具</strong>}
                  <ul>
                    {v.warnings.map((w, i) => (
                      <li key={i}>
                        {w.roomId && roomNames.get(w.roomId) + ' · '}
                        {w.message}
                      </li>
                    ))}
                  </ul>
                  <button
                    className="primary"
                    disabled={!v.furniture.length || results.version !== version}
                    onClick={() => {
                      apply(next)
                      close()
                    }}
                  >
                    套用{v.name}
                  </button>
                </article>
              )
            })}
          </div>
          <button onClick={() => show(undefined)}>調整偏好</button>
        </>
      )}
    </dialog>
  )
}

function Preview({ plan, variant }: { plan: PlanV1; variant: LayoutVariant }) {
  const fresh = new Set(variant.furniture.map((f) => f.id))
  const walls = new Map(plan.walls?.map((w) => [w.id, w]))
  return (
    <svg role="img" aria-label={variant.name + '平面預覽'} viewBox={layoutViewBox(plan)}>
      {plan.rooms?.map((r) => (
        <polygon
          key={r.id}
          points={r.polygon.map(pt).join(' ')}
          fill="white"
          stroke="#3B4553"
          strokeWidth={40}
        />
      ))}
      {plan.walls?.map((w) => (
        <line
          key={w.id}
          x1={w.a.x}
          y1={w.a.y}
          x2={w.b.x}
          y2={w.b.y}
          stroke="#26303D"
          strokeWidth={w.thickness}
        />
      ))}
      {plan.openings?.map((o) => {
        const wall = walls.get(o.wallId)!
        const [a, b] = openingJambs(o, wall)
        return (
          <line
            key={o.id}
            x1={a[0]}
            y1={a[1]}
            x2={b[0]}
            y2={b[1]}
            stroke={o.type === 'window' ? '#92cadb' : 'white'}
            strokeWidth={wall.thickness + 15}
          />
        )
      })}
      {plan.furniture?.map((f) => (
        <g key={f.id} transform={'translate(' + pt(f.at) + ') rotate(' + f.rotation + ')'}>
          <title>{f.label}</title>
          <rect
            x={-f.size.w / 2}
            y={-f.size.d / 2}
            width={f.size.w}
            height={f.size.d}
            rx={50}
            fill={fresh.has(f.id) ? '#EBE4D7' : '#bac0bf'}
            stroke="#3B4553"
            strokeWidth={36}
          />
          <g stroke="#3B4553">
            <FurnitureSymbol item={f} />
          </g>
          <path
            d={'M' + -f.size.w / 2 + ' ' + -f.size.d / 2 + 'h' + f.size.w}
            stroke="#3B4553"
            strokeWidth={90}
          />
        </g>
      ))}
    </svg>
  )
}
