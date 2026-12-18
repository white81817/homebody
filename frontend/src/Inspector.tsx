import ReplacePicker from './ReplacePicker'
import RoomFinishes from './RoomFinishes'
import { Trash2, RotateCw, RotateCcw } from 'lucide-react'
import { wallLength } from './lib/plan/derive'
import {
  type OpeningType,
  OPENING_LABELS,
  deleteWall,
  deleteOpening,
  updateWall,
  updateRoom,
  updateOpening,
} from './lib/plan/edit'
import { ROOM_TYPE_LABELS, type RoomType, ROOM_NAME_PRESETS } from './lib/plan/roomTypes'
import { angle, replaceItem } from './lib/furniture/snap'
import type { FurnitureInstance } from './lib/plan/types.gen'
import type { Tools } from './Workspace'

function Field({
  label,
  value,
  min = 0,
  max = 20000,
  change,
}: {
  label: string
  value: number
  min?: number
  max?: number
  change: (v: number) => void
}) {
  return (
    <label>
      {label}
      <input
        key={value}
        type="number"
        min={min}
        max={max}
        defaultValue={value}
        required
        onKeyDown={(e) => {
          if (e.key === 'Enter') e.currentTarget.blur()
        }}
        onBlur={(e) => {
          if (e.target.checkValidity() && e.target.valueAsNumber !== value) {
            change(e.target.valueAsNumber)
            e.target.value = String(value)
          } else e.target.value = String(value)
        }}
      />
    </label>
  )
}
const swatches = [
  ['奶油白', '#F2EDE4'],
  ['暖沙米', '#DDD3C3'],
  ['燕麥灰', '#B8B2A6'],
  ['莫蘭迪灰', '#7D848D'],
  ['深岩灰', '#3B4553'],
  ['焦糖棕', '#A46B43'],
  ['胡桃深木', '#5C4033'],
  ['原木淺橡', '#C9A77D'],
  ['鼠尾草綠', '#7E9382'],
  ['霧霾藍', '#6E8499'],
  ['酒紅點綴', '#6F1710'],
  ['霧黑', '#26292E'],
]
const materials = [
  ['fabric', '布藝'],
  ['leather', '皮革'],
  ['wood_light', '淺原木'],
  ['wood_walnut', '胡桃木'],
  ['stone', '岩板／石材'],
  ['matte_lacquer', '霧面烤漆'],
  ['metal', '金屬'],
  ['glass', '玻璃'],
] as const

function FurnitureAppearance({
  item,
  plan,
  commit,
}: Pick<Tools, 'plan' | 'commit'> & { item: FurnitureInstance }) {
  function update(changes: Pick<FurnitureInstance, 'color' | 'material'>) {
    const next = { ...item, ...changes }
    if (!next.color) delete next.color
    if (!next.material) delete next.material
    commit(replaceItem(plan, next))
  }
  return (
    <section className="appearance">
      <h3>外觀顏色與材質</h3>
      <div className="swatches" role="group" aria-label="顏色">
        {swatches.map(([name, color]) => (
          <button
            key={color}
            aria-label={name}
            title={name}
            aria-pressed={item.color?.toUpperCase() === color}
            style={{ backgroundColor: color }}
            onClick={() => update({ color })}
          />
        ))}
      </div>
      <div className="custom-color">
        <label>
          <input
            type="color"
            value={item.color ?? '#F2EDE4'}
            onChange={(e) => update({ color: e.target.value })}
          />
          自訂顏色
        </label>
        <button
          disabled={!item.material && !item.color}
          onClick={() => update({ color: null, material: null })}
        >
          恢復預設
        </button>
      </div>
      <div className="materials" role="group" aria-label="材質">
        {materials.map(([value, label]) => (
          <button
            key={value}
            aria-pressed={item.material === value}
            onClick={() => update({ material: item.material === value ? null : value })}
          >
            {label}
          </button>
        ))}
      </div>
    </section>
  )
}

export function FurnitureTools({
  plan,
  commit,
  selection,
  select,
  appearance,
}: Tools & { appearance?: boolean }) {
  const f = plan.furniture?.find((x) => x.id === selection)
  if (!f) return null
  return (
    <div className="itemtools">
      <b>{f.label}</b>
      <div className="row">
        {[-1, 1].map((i) => (
          <button
            key={i}
            title={i === 1 ? '順時針旋轉 (R)' : '逆時針旋轉 (⇧R)'}
            onClick={() =>
              commit(
                replaceItem(plan, {
                  ...f,
                  rotation: angle(f.rotation + i * 15),
                }),
              )
            }
          >
            {i === 1 ? <RotateCw /> : <RotateCcw />}15°
          </button>
        ))}
        {Math.round(f.rotation)}°
        <button
          title="移除家具 (Delete)"
          onClick={() => {
            commit({
              ...plan,
              furniture: plan.furniture?.filter((x) => x.id !== selection),
            })
            select('')
          }}
        >
          <Trash2 />
        </button>
      </div>
      <ReplacePicker plan={plan} item={f} commit={commit} />
      {appearance && <FurnitureAppearance item={f} plan={plan} commit={commit} />}
    </div>
  )
}
export default function Inspector(tools: Tools) {
  const { plan, selection: id, select, commit } = tools
  const wall = plan.walls?.find((x) => x.id === id)
  const o = plan.openings?.find((x) => x.id === id)
  const r = plan.rooms?.find((x) => x.id === id)
  const f = plan.furniture?.find((x) => x.id === id)
  const remove = (
    <button
      onClick={() => {
        commit(wall ? deleteWall(plan, id) : deleteOpening(plan, id))
        select('')
      }}
    >
      <Trash2 />
      {wall ? '刪除牆與門窗' : '刪除門窗'}
    </button>
  )
  if (wall)
    return (
      <section>
        <h3>牆面 {Math.round(wallLength(wall))} mm</h3>
        {wall.needsReview && (
          <button className="primary" onClick={() => commit(updateWall(plan, id, { needsReview: false }))}>
            確認虛線隔間
          </button>
        )}
        <Field
          label="牆厚"
          min={50}
          max={600}
          value={wall.thickness}
          change={(thickness) => commit(updateWall(plan, id, { thickness }))}
        />
        <Field
          label="牆高"
          min={500}
          value={wall.height ?? plan.defaults?.wallHeight ?? 3000}
          change={(height) => commit(updateWall(plan, id, { height }))}
        />
        {remove}
      </section>
    )
  if (o)
    return (
      <section>
        <h3>門窗設定</h3>
        <select
          aria-label="門窗種類"
          value={o.type}
          onChange={(e) => commit(updateOpening(plan, id, { type: e.target.value as OpeningType }))}
        >
          {Object.entries(OPENING_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        {(['offset', 'width', 'sill', 'height'] as const).map((k, i) => (
          <Field
            key={k}
            label={['距牆起點', '寬度', '底部離地', '高度'][i]}
            min={i % 2}
            max={i ? 20000 : 1000000}
            value={o[k]}
            change={(v) => commit(updateOpening(plan, id, { [k]: v }))}
          />
        ))}
        {remove}
      </section>
    )
  if (r)
    return (
      <section>
        <h3>空間設定</h3>
        <label>
          名稱
          <input
            list="names"
            key={r.name}
            defaultValue={r.name}
            maxLength={40}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.nativeEvent.isComposing) e.currentTarget.blur()
            }}
            onBlur={(e) => {
              const name = e.target.value.trim()
              if (name && name !== r.name) commit(updateRoom(plan, id, { name }))
              else e.target.value = r.name
            }}
          />
        </label>
        <datalist id="names">
          {ROOM_NAME_PRESETS.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </datalist>
        <label>
          空間類型
          <select
            value={r.type}
            onChange={(e) => commit(updateRoom(plan, id, { type: e.target.value as RoomType }))}
          >
            {Object.entries(ROOM_TYPE_LABELS).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <Field
          label="天花板高"
          min={500}
          value={r.ceilingHeight ?? plan.defaults?.ceilingHeight ?? 2800}
          change={(ceilingHeight) => commit(updateRoom(plan, id, { ceilingHeight }))}
        />
        <RoomFinishes {...tools} locked />
      </section>
    )
  if (f)
    return (
      <section>
        <FurnitureTools {...tools} />
        {(['w', 'd', 'h'] as const).map((k, i) => (
          <Field
            key={k}
            label={['寬度', '深度', '高度'][i]}
            min={1}
            value={f.size[k]}
            change={(v) => commit(replaceItem(plan, { ...f, size: { ...f.size, [k]: v } }))}
          />
        ))}
        <Field
          label="底部離地"
          value={f.elevation ?? 0}
          change={(elevation) => commit(replaceItem(plan, { ...f, elevation }))}
        />
        <FurnitureAppearance item={f} plan={plan} commit={commit} />
        <p>拖曳圓點旋轉，按住 Shift 可自由旋轉或暫停靠牆吸附。紅框表示家具與牆重疊。</p>
      </section>
    )
  return (
    <section>
      <h3>空間清單</h3>
      {plan.rooms?.map((r, i) => (
        <button className="room" key={r.id} onClick={() => select(r.id)}>
          <small>{String(i + 1).padStart(2, '0')}</small>
          {r.name}
        </button>
      ))}
    </section>
  )
}
