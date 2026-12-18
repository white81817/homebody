import { useState } from 'react'
import type { Tools } from './Workspace'
import { applyRoomFinishes, applyStylePreset, finishes, STYLE_PRESETS } from './StylePresets'
import { FinishThumb } from './VisualThumb'
const headings = { ceiling: '天花板樣式', floor: '地板材質', wall: '牆面／主牆木作' }
type Props = Pick<Tools, 'plan' | 'selection' | 'commit'>
export function StylePanel(props: Props) {
  return (
    <details className="style-panel">
      <summary>裝潢與風格</summary>
      <RoomFinishes key={props.selection} {...props} />
    </details>
  )
}
export default function RoomFinishes({
  plan,
  selection,
  commit,
  locked = false,
}: Props & { locked?: boolean }) {
  const [id, set] = useState(selection)
  const [sync, toggle] = useState(true)
  const room = plan.rooms?.find((r) => r.id === (locked ? selection : id)) ?? plan.rooms?.[0]
  if (!room) return <p>請先完成房間校正。</p>
  const current = room.finishes
  const preset = STYLE_PRESETS.find(
    (s) =>
      s.finishes.wall === current?.wall &&
      s.finishes.floor === current?.floor &&
      s.finishes.ceiling === current?.ceiling,
  )
  return (
    <div className="room-style">
      {!locked && (
        <select aria-label="裝潢空間" value={room.id} onChange={(e) => set(e.target.value)}>
          {plan.rooms?.map((r) => (
            <option key={r.id} value={r.id}>
              {r.name}
            </option>
          ))}
        </select>
      )}
      <h3>整室風格一鍵套用</h3>
      <label>
        <input type="checkbox" checked={sync} onChange={(e) => toggle(e.target.checked)} />
        同步調整家具配色與材質
      </label>
      <button
        className="primary"
        disabled={!current}
        onClick={() =>
          commit(
            preset
              ? applyStylePreset(plan, preset.id, { applyAll: true, harmonizeFurniture: sync })
              : applyRoomFinishes(plan, room.id, current ?? {}, true),
          )
        }
      >
        套用到全室
      </button>
      <div className="visual-grid">
        {STYLE_PRESETS.map((s) => (
          <button
            key={s.id}
            title={s.description}
            aria-pressed={preset === s}
            onClick={() =>
              commit(applyStylePreset(plan, s.id, { roomId: room.id, harmonizeFurniture: sync }))
            }
          >
            <FinishThumb option={s} />
            {s.label}
          </button>
        ))}
      </div>
      {(['ceiling', 'floor', 'wall'] as const).map((k) => (
        <div key={k}>
          <h3>{headings[k]}</h3>
          <div className="visual-grid">
            {finishes[k].map((o) => (
              <button
                key={o.id}
                title={o.description}
                aria-pressed={current?.[k] === o.id}
                onClick={() => commit(applyRoomFinishes(plan, room.id, { [k]: o.id }))}
              >
                <FinishThumb option={o} />
                {o.label}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}
