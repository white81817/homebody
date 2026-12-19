import { pinchStep } from './lib/plan/pinch'
import MobileSheet from './MobileSheet'
import { StylePanel } from './RoomFinishes'
import { FurnitureSymbol } from './FurnitureSymbol'
import { useState, useRef, useEffect, useMemo, type PointerEvent } from 'react'
import {
  MousePointer2,
  PencilRuler,
  DoorOpen,
  Ruler,
  Sofa,
  Minus,
  Plus,
  Maximize,
  Hand,
  TriangleAlert,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, message } from './lib/api'
import { pt, wallLength, openingJambs, roomAnchor, deriveRooms } from './lib/plan/derive'
import { type P, sub, add, dist, closestOnSegment, signedArea } from './lib/plan/geom'
import {
  snapPoint,
  allNodes,
  addWall,
  addOpening,
  moveWall,
  moveNode,
  snapToGrid,
  moveOpeningTo,
  calibrate,
  OPENING_LABELS,
  type OpeningType,
} from './lib/plan/edit'
import type { CatalogItem, PlanV1, Issue } from './lib/plan/types.gen'
import { angle, clashes, instance, replaceItem, snap } from './lib/furniture/snap'
import type { Tools } from './Workspace'
import Catalog from './Catalog'
import AutoLayout from './AutoLayout'
import Inspector from './Inspector'
import { AreaCalibration } from './AreaCalibration'

function bounds({ walls = [], source }: PlanV1) {
  const points = walls.flatMap((w) => [pt(w.a), pt(w.b)])
  if (source) {
    const { originPx: o, mmPerPx: k } = source.transform
    const { x, y, width, height } = source.crop ?? {
      x: 0,
      y: 0,
      width: source.widthPx,
      height: source.heightPx,
    }
    points.push([(x - o.x) * k, (y - o.y) * k], [(x + width - o.x) * k, (y + height - o.y) * k])
  }
  if (!points.length) points.push([0, 0], [8000, 6000])
  const xs = points.map((p) => p[0]),
    ys = points.map((p) => p[1])
  const x = Math.min(...xs),
    y = Math.min(...ys)
  return { x: x - 500, y: y - 500, w: Math.max(...xs) - x + 1000, h: Math.max(...ys) - y + 1000 }
}
function nearest(plan: PlanV1, p: P) {
  return plan.walls?.map((w) => ({ w, ...closestOnSegment(p, pt(w.a), pt(w.b)) })).sort((a, b) => a.d - b.d)[0]
}
const modes = [
  ['select', '選取', MousePointer2],
  ['pan', '平移', Hand],
  ['wall', '畫牆', PencilRuler],
  ['opening', '門窗', DoorOpen],
  ['scale', '校正比例', Ruler],
] as const
type Mode = (typeof modes)[number][0]
type Drag = {
  kind: 'node' | 'opening' | 'wall' | 'item' | 'rotate' | 'pan' | 'draw'
  spacePointer?: number
  start: P
  id: string
  client: P
}
const hints = {
  select: '拖曳端點、牆或門窗調整位置，點選房間可改名。',
  pan: '拖曳平面圖移動視野。',
  wall: '點選起點與終點畫牆，可吸附牆線。',
  opening: '選擇種類後點選牆面，放置門窗。',
  scale: '在圖上點選或拖曳已知長度的兩端。',
}
export default function Editor(tools: Tools & { issues: Issue[]; savedVersion?: number }) {
  const { plan, commit, selection, select, issues } = tools
  const [image, setImage] = useState('')
  const [residuals, toggleResiduals] = useState(false)
  const [error, fail] = useState('')
  const [opacity, fade] = useState(0.58)
  const [mode, setMode] = useState<Mode>('select')
  const [spacePan, setSpacePan] = useState(false)
  const activeMode = spacePan ? 'pan' : mode
  const [type, setType] = useState<OpeningType>('door')
  const [catalog, show] = useState(false)
  const [start, begin] = useState<P>()
  const [end, finish] = useState<P>()
  const [cursor, move] = useState<P>()
  const [preview, previewPlan] = useState<PlanV1>()
  const [box, setBox] = useState(() => bounds(plan))
  const svg = useRef<SVGSVGElement>(null)
  const drag = useRef<Drag>()
  const item = useRef<CatalogItem | null>(null)
  const { source, id } = plan
  const tr = source?.transform
  const live = preview ?? plan
  const walls = live.walls ?? []
  const diag = useMemo(() => deriveRooms(plan).diagnostics, [plan])
  const imported = plan.extraction?.warnings ?? plan.scan?.warnings ?? []
  const warnings = [...issues, ...imported]
  if (diag.danglingWallIds.length)
    warnings.push({
      code: 'DANGLING_WALL',
      message: '有未封閉的牆線，請檢查端點。',
      refs: diag.danglingWallIds,
    })
  if (diag.collapsedFaces)
    warnings.push({ code: 'COLLAPSED_ROOM', message: '牆厚超過可用空間，請檢查房間邊界。' })
  useEffect(() => {
    if (!source) return
    let active = true,
      url = ''
    api
      .image(id)
      .then((blob) => {
        if (active) setImage((url = URL.createObjectURL(blob)))
      })
      .catch((e) => fail(message(e)))
    return () => {
      active = false
      URL.revokeObjectURL(url)
    }
  }, [id, source])
  useEffect(() => {
    function isSpace(e: KeyboardEvent) {
      return e.code === 'Space' || e.key === ' '
    }
    function hold(e: KeyboardEvent) {
      if (
        !isSpace(e) ||
        e.defaultPrevented ||
        e.ctrlKey ||
        e.metaKey ||
        e.altKey ||
        e.isComposing ||
        e.keyCode === 229 ||
        (e.target instanceof Element && e.target.closest('input,textarea,select,[contenteditable]')) ||
        document.querySelector(
          'dialog[open], [role="dialog"]:not([hidden]), [aria-modal="true"]:not(dialog):not([hidden]), .measure',
        )
      )
        return
      e.preventDefault()
      if (!e.repeat && !drag.current) setSpacePan(true)
    }
    function release() {
      const pointer = drag.current?.spacePointer
      if (pointer !== undefined) {
        drag.current = undefined
        if (svg.current?.hasPointerCapture(pointer)) svg.current.releasePointerCapture(pointer)
      }
      setSpacePan(false)
    }
    function up(e: KeyboardEvent) {
      if (isSpace(e)) release()
    }
    window.addEventListener('keydown', hold)
    window.addEventListener('keyup', up)
    window.addEventListener('blur', release)
    return () => {
      window.removeEventListener('keydown', hold)
      window.removeEventListener('keyup', up)
      window.removeEventListener('blur', release)
    }
  }, [])
  function applyScale(next: PlanV1) {
    if (next === plan) {
      fail('比例超出可用範圍，請重新選擇尺寸。')
      return
    }
    commit(next)
    setBox(bounds(next))
    tool('select')
  }
  function tool(m: Mode) {
    setMode(m)
    begin(undefined)
    finish(undefined)
    move(undefined)
    drag.current = undefined
    previewPlan(undefined)
    fail('')
  }
  useEffect(() => {
    function command(e: Event) {
      switch ((e as CustomEvent).detail) {
        case 'cancel':
          tool('select')
          break
        case 'fit':
          setBox(bounds(plan))
          break
        case 'zoomIn':
          zoom(0.8)
          break
        case 'zoomOut':
          zoom(1.25)
      }
    }
    window.addEventListener('homebody:view-command', command)
    return () => window.removeEventListener('homebody:view-command', command)
  })
  const unit = Math.max(box.w, box.h) / 820
  function point(e: { clientX: number; clientY: number }): P {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.current!.getScreenCTM()!.inverse())
    return [p.x, p.y]
  }
  function zoom(k: number, p: P = [box.x + box.w / 2, box.y + box.h / 2]) {
    if (unit * k < 0.35 || unit * k > 600) return
    setBox({ x: p[0] + (box.x - p[0]) * k, y: p[1] + (box.y - p[1]) * k, w: box.w * k, h: box.h * k })
  }
  function place(c: CatalogItem, p?: P) {
    const room =
      plan.rooms?.find((r) => r.id === selection) ??
      [...(plan.rooms ?? [])].sort((a, b) => signedArea(b.polygon.map(pt)) - signedArea(a.polygon.map(pt)))[0]
    const f = instance(c, p ?? (room ? roomAnchor(room) : [box.x + box.w / 2, box.y + box.h / 2]), walls)
    commit({ ...plan, furniture: [...(plan.furniture ?? []), f] })
    select(f.id)
    tool('select')
    show(false)
  }
  function draw(p: P) {
    const q = mode === 'wall' ? snapPoint(plan, p, unit * 10, start) : p
    if (!start) {
      begin(q)
      move(q)
      return
    }
    if (mode === 'scale') {
      if (dist(start, q) < (tr?.mmPerPx ?? 1) * 20) {
        fail('校正線太短，請選擇較長的尺寸。')
        return
      }
      finish(q)
      fail('')
    } else if (dist(start, q) >= 100) {
      commit(addWall(plan, start, q))
      begin(undefined)
    }
  }
  const selected = plan.furniture?.find((f) => f.id === selection)
  const touches = useRef(new Map<number, P>())
  const pinching = useRef(false)
  function finishTouch(e: PointerEvent<SVGSVGElement>) {
    const active = touches.current
    if (!active.delete(e.pointerId)) return false
    const consumed = pinching.current
    if (!active.size) pinching.current = false
    return consumed
  }
  function down(e: PointerEvent<SVGSVGElement>) {
    if (end || e.button > 1) return
    const p = point(e)
    const { kind, id = '', node } = (e.target as SVGElement).dataset
    const client: P = [e.clientX, e.clientY]
    e.currentTarget.setPointerCapture(e.pointerId)
    if (e.pointerType === 'touch') {
      touches.current.set(e.pointerId, client)
      if (touches.current.size >= 2) {
        pinching.current = true
        drag.current = undefined
        previewPlan(undefined)
        return
      }
    }
    if (activeMode === 'pan' || e.button === 1) {
      drag.current = {
        kind: 'pan',
        id,
        start: p,
        client,
        spacePointer: spacePan ? e.pointerId : undefined,
      }
      return
    }
    if (mode === 'wall' || mode === 'scale') {
      if (!start) drag.current = { kind: 'draw', id, start: p, client }
      draw(p)
      return
    }
    if (mode === 'opening') {
      const hit = nearest(plan, p)
      if (hit && hit.d <= hit.w.thickness / 2 + unit * 10) {
        const result = addOpening(plan, hit.w.id, type, hit.t * wallLength(hit.w))
        commit(result.plan)
        select(result.id ?? '')
        tool('select')
        show(false)
      } else fail('請點選牆線以加入門窗。')
      return
    }
    if (kind === 'item' && id === selected?.id && window.matchMedia?.('(max-width: 790px)').matches)
      window.dispatchEvent(new CustomEvent('homebody:open-sheet'))
    select(id)
    if (id) show(false)
    if (kind === 'wall' || kind === 'node' || kind === 'opening' || kind === 'item' || kind === 'rotate')
      drag.current = { kind, id, start: node ? JSON.parse(node) : p, client }
  }
  function motion(e: PointerEvent<SVGSVGElement>, release = false) {
    const active = touches.current
    if (release && finishTouch(e)) return
    if (active.has(e.pointerId)) {
      const { left, top, width, height } = e.currentTarget.getBoundingClientRect()
      const pair = (): [P, P] => {
        const [a, b] = Array.from(active.values(), ([x, y]): P => [x - left - width / 2, y - top - height / 2])
        return [a, b]
      }
      const prev = pair()
      active.set(e.pointerId, [e.clientX, e.clientY])
      if (active.size === 2) {
        const next = pair()
        setBox((b) => pinchStep(prev, next, b, width, height))
      }
      if (pinching.current) return
    }
    const p = point(e)
    const d = drag.current
    if (release) drag.current = undefined
    if (!spacePan && start && !end) move(mode === 'wall' ? snapPoint(plan, p, unit * 10, start) : p)
    if (!d) return
    const delta = sub(p, d.start)
    if (d.kind === 'pan') {
      setBox({ ...box, x: box.x - delta[0], y: box.y - delta[1] })
      return
    }
    if (release) previewPlan(undefined)
    if (dist(d.client, [e.clientX, e.clientY]) < 4) return
    if (d.kind === 'draw') {
      if (release) draw(p)
      return
    }
    let next = plan
    if (d.kind === 'node') next = moveNode(plan, d.start, snapPoint(plan, p, 10 * unit, d.start, d.start))
    if (d.kind === 'wall') next = moveWall(plan, d.id, snapToGrid(delta))
    if (d.kind === 'opening') {
      const hit = nearest(plan, p)
      next = moveOpeningTo(plan, d.id, p, hit && hit.d < 200 ? hit.w.id : undefined)
    }
    const f = plan.furniture?.find((x) => x.id === d.id)
    if (f) {
      const [x, y] = sub(p, pt(f.at))
      next = replaceItem(
        plan,
        d.kind === 'rotate'
          ? { ...f, rotation: angle((Math.atan2(x, -y) * 180) / Math.PI, e.shiftKey) }
          : snap(f, add(pt(f.at), delta), walls, e.shiftKey),
      )
    }
    if (release) commit(next)
    else previewPlan(next)
  }
  return (
    <div className="workarea">
      <div className="stage">
        <div className="bar">
          {modes.map(([m, label, Icon]) => (
            <button key={m} className={activeMode === m ? 'active' : ''} onClick={() => tool(m)}>
              <Icon />
              {label}
            </button>
          ))}
          <button
            className={catalog ? 'active' : ''}
            onClick={() => {
              if (catalog && document.querySelector('.mobile-sheet[data-stop="peek"]')) {
                window.dispatchEvent(new CustomEvent('homebody:open-sheet'))
              } else show(!catalog)
              tool('select')
            }}
          >
            <Sofa />
            家具
          </button>
          <AutoLayout
            plan={plan}
            version={tools.savedVersion}
            apply={(next) => {
              tool('select')
              select('')
              commit(next)
            }}
          />
        </div>
        <div className="hint">
          {mode === 'opening' && (
            <select value={type} onChange={(e) => setType(e.target.value as OpeningType)}>
              {Object.entries(OPENING_LABELS).map(([k, v]) => (
                <option value={k} key={k}>
                  {v}
                </option>
              ))}
            </select>
          )}{' '}
          {hints[activeMode]}
          {start && ' Esc 取消'}
        </div>
        <svg
          ref={svg}
          className={'plan ' + activeMode}
          viewBox={[box.x, box.y, box.w, box.h].join(' ')}
          onWheel={(e) => zoom(e.deltaY > 0 ? 1.12 : 1 / 1.12, point(e))}
          onPointerDown={down}
          onPointerMove={(e) => motion(e)}
          onPointerUp={(e) => motion(e, true)}
          onLostPointerCapture={(e) => {
            if (touches.current.has(e.pointerId) && !finishTouch(e)) {
              drag.current = undefined
              previewPlan(undefined)
            }
          }}
          onPointerCancel={(e) => {
            if (finishTouch(e)) return
            if (spacePan) drag.current = undefined
            else tool('select')
          }}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            if (item.current) {
              place(item.current, point(e))
              item.current = null
            }
          }}
        >
          {tr && source && image && (
            <>
              {source.crop && (
                <clipPath id="unit-clip">
                  <rect
                    x={(source.crop.x - tr.originPx.x) * tr.mmPerPx}
                    y={(source.crop.y - tr.originPx.y) * tr.mmPerPx}
                    width={source.crop.width * tr.mmPerPx}
                    height={source.crop.height * tr.mmPerPx}
                  />
                </clipPath>
              )}
              <image
                clipPath={source.crop ? 'url(#unit-clip)' : undefined}
                href={image}
                x={-tr.originPx.x * tr.mmPerPx}
                y={-tr.originPx.y * tr.mmPerPx}
                width={source.widthPx * tr.mmPerPx}
                height={source.heightPx * tr.mmPerPx}
                opacity={opacity}
              />
            </>
          )}
          {live.rooms?.map((r) => {
            const [x, y] = roomAnchor(r)
            return (
              <g key={r.id}>
                <polygon
                  data-id={r.id}
                  points={r.polygon.map((p) => pt(p).join(',')).join(' ')}
                  fill="#3b4b61"
                  fillOpacity={selection === r.id ? 0.21 : 0.045}
                />
                <text
                  data-id={r.id}
                  x={x}
                  y={y}
                  style={{ fontSize: unit * 14 }}
                  textAnchor="middle"
                  dominantBaseline="middle"
                  paintOrder="stroke"
                  stroke="white"
                  strokeWidth={unit * 5}
                  fill="#1B222C"
                  fontWeight="600"
                >
                  {r.name}
                </text>
              </g>
            )
          })}
          {walls.map((w) => (
            <line
              data-id={w.id}
              data-kind="wall"
              key={w.id}
              x1={w.a.x}
              y1={w.a.y}
              x2={w.b.x}
              y2={w.b.y}
              stroke={selection === w.id ? '#6F1710' : w.needsReview ? '#ae3389' : '#26303D'}
              strokeDasharray={w.needsReview ? `${unit * 10} ${unit * 5}` : undefined}
              strokeWidth={w.thickness}
              strokeLinecap={w.needsReview ? 'butt' : 'square'}
            />
          ))}
          {live.openings?.map((o) => {
            const w = walls.find((w) => w.id === o.wallId)!
            const [a, b] = openingJambs(o, w)
            const c = selection === o.id ? '#6F1710' : o.type === 'window' ? '#2487a2' : '#b07a36'
            return (
              <g
                key={o.id}
                transform={
                  'translate(' + a + ') rotate(' + (Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI + ')'
                }
              >
                <rect
                  data-kind="opening"
                  data-id={o.id}
                  y={-w.thickness * 0.6}
                  width={o.width}
                  height={w.thickness * 1.2}
                  fill={o.type === 'window' ? '#d7f1f7' : '#fff5db'}
                  stroke={c}
                  strokeWidth={unit * 2}
                />
                {o.swing && o.type === 'door' && (
                  <g
                    pointerEvents="none"
                    transform={
                      'translate(' +
                      (o.swing.hinge === 'a' ? 0 : o.width) +
                      ' 0) scale(' +
                      (o.swing.hinge === 'a' ? 1 : -1) +
                      ' ' +
                      (o.swing.side === 'right' ? 1 : -1) +
                      ')'
                    }
                    fill="none"
                    stroke={c}
                    strokeWidth={unit * 1.5}
                  >
                    <path d={'M0 0V' + o.width + ' A' + o.width + ' ' + o.width + ' 0 0 0 ' + o.width + ' 0'} />
                  </g>
                )}
                <line
                  pointerEvents="none"
                  x2={o.width}
                  stroke={c}
                  strokeWidth={unit * 1.6}
                  strokeDasharray={o.type === 'window' ? undefined : unit * 5}
                />
              </g>
            )
          })}
          {residuals &&
            live.annotations?.map((a, i) => {
              const residual = a.residualPct ?? 0
              const color = Math.abs(residual) > 2 ? '#6F1710' : '#26303D'
              return (
                <g key={i} pointerEvents="none" fill={color}>
                  <line x1={a.a.x} y1={a.a.y} x2={a.b.x} y2={a.b.y} stroke={color} strokeWidth={unit * 2} />
                  <text
                    x={(a.a.x + a.b.x) / 2}
                    y={(a.a.y + a.b.y) / 2}
                    textAnchor="middle"
                    fontWeight="600"
                    fontSize={unit * 13}
                    paintOrder="stroke"
                    stroke="#fff"
                    strokeWidth={unit * 4}
                  >
                    {a.valueMm} mm ({residual.toFixed(1)}%)
                  </text>
                </g>
              )
            })}
          {live.furniture?.map((f) => {
            const { w, d } = f.size
            const fill = f.color ? `color-mix(in srgb, ${f.color} 55%, white)` : '#f4d7ad'
            const color = clashes(f, walls)
              ? '#d32929'
              : selection === f.id
                ? '#6F1710'
                : f.color
                  ? '#3B4553'
                  : '#866646'
            return (
              <g key={f.id} transform={'translate(' + pt(f.at) + ') rotate(' + f.rotation + ')'}>
                <rect
                  data-id={f.id}
                  data-kind="item"
                  x={-w / 2}
                  y={-d / 2}
                  width={w}
                  height={d}
                  fill={fill}
                  stroke={color}
                  strokeWidth={unit * 2}
                />
                <g stroke={color}>
                  <FurnitureSymbol item={f} />
                </g>
                <path
                  d={'M' + -w / 2 + ' ' + -d / 2 + 'h' + w}
                  stroke={color}
                  strokeWidth={unit * 5}
                  pointerEvents="none"
                />
                <text
                  pointerEvents="none"
                  paintOrder="stroke"
                  stroke={fill}
                  strokeWidth={unit * 3}
                  fontSize={Math.min(unit * 12, d * 0.55, w / Math.max(1, f.label?.length ?? 1))}
                  textAnchor="middle"
                  dominantBaseline="middle"
                >
                  {f.label}
                </text>
                {selection === f.id && (
                  <>
                    <line y1={-d / 2} y2={-d / 2 - unit * 30} stroke={color} strokeWidth={unit * 2} />
                    <circle
                      data-id={f.id}
                      data-kind="rotate"
                      cy={-d / 2 - unit * 30}
                      r={unit * 8}
                      fill={color}
                    />
                  </>
                )}
              </g>
            )
          })}
          {mode === 'select' &&
            allNodes(live).map((p) => (
              <circle
                data-kind="node"
                data-node={JSON.stringify(p)}
                key={String(p)}
                cx={p[0]}
                cy={p[1]}
                r={unit * 5}
                fill="#fff"
                stroke="#354357"
                strokeWidth={unit * 2}
              />
            ))}
          {start && cursor && mode === 'wall' && (
            <text
              x={(start[0] + cursor[0]) / 2}
              y={(start[1] + cursor[1]) / 2 - unit * 10}
              textAnchor="middle"
              fontSize={unit * 15}
              paintOrder="stroke"
              stroke="white"
              strokeWidth={unit * 5}
            >
              {Math.round(dist(start, cursor))} mm
            </text>
          )}
          {start && cursor && (
            <line
              x1={start[0]}
              y1={start[1]}
              x2={(end ?? cursor)[0]}
              y2={(end ?? cursor)[1]}
              stroke="#6F1710"
              strokeWidth={unit * 4}
              strokeLinecap="round"
            />
          )}
        </svg>
        <div className="bar zoom">
          <button title="縮小 (-)" onClick={() => zoom(1.25)}>
            <Minus />
          </button>
          <button title="符合畫面 (0)" onClick={() => setBox(bounds(plan))}>
            <Maximize />
          </button>
          <button title="放大 (+)" onClick={() => zoom(0.8)}>
            <Plus />
          </button>
        </div>
        {error && <div role="alert">{error}</div>}
        {start && end && (
          <form
            className="measure"
            onSubmit={(e) => {
              e.preventDefault()
              const length = Number(new FormData(e.currentTarget).get('length'))
              const next = calibrate(plan, start, end, length)
              applyScale(next)
            }}
          >
            <label>
              實際長度（mm）
              <input name="length" type="number" required autoFocus min="100" max="100000" />
            </label>
            <p>依比例調整目前平面，保留修改與家具實際大小。</p>
            <button className="primary">套用比例</button>{' '}
            <button type="button" onClick={() => tool('select')}>
              取消
            </button>
          </form>
        )}
      </div>
      <MobileSheet context={catalog ? 'catalog' : selected?.id} name={catalog ? undefined : selected?.label}>
      <aside>
        <StylePanel {...tools} />
        {catalog ? (
          <Catalog projectId={id} place={place} drag={(c) => (item.current = c)} />
        ) : (
          <>
            <AreaCalibration plan={plan} apply={applyScale} line={() => tool('scale')} />
            {plan.reconstruction && (
              <section>
                <h3>{plan.reconstruction.input === 'video' ? '影片' : '照片'}重建草稿</h3>
                {imported.some((w) => w.code === 'DEMO_RESULT') && (
                  <strong className="demo-badge">示範結果 · DEMO_RESULT</strong>
                )}
                <p>
                  模型自評信心 {Math.round(plan.reconstruction.confidence * 100)}%
                  {plan.reconstruction.estimatedErrorMm != null && (
                    <> · 預估誤差約 {plan.reconstruction.estimatedErrorMm} mm</>
                  )}
                  <br />請先核對現場尺寸，再調整牆面與門窗。
                </p>
                <Link className="primary" to={'/p/' + id + '/3d'}>查看 3D 重建結果</Link>
              </section>
            )}
            {source && (
              <section>
                <small>
                  {source.scaleMethod === 'user_calibration'
                    ? '手動校正'
                    : source.scaleMethod === 'user_area'
                      ? '面積校正'
                      : source.scaleMethod === 'assumed'
                        ? '比例待確認'
                        : '依圖面標註'}{' '}
                  · {source.transform.mmPerPx.toFixed(2)} mm/px
                </small>
                <label>
                  底圖不透明度
                  <input
                    type="range"
                    min={0}
                    max={1}
                    step=".01"
                    value={opacity}
                    onChange={(e) => fade(+e.target.value)}
                  />
                </label>
                {!!plan.annotations?.length && (
                  <label>
                    <input
                      type="checkbox"
                      checked={residuals}
                      onChange={(e) => toggleResiduals(e.target.checked)}
                    />{' '}
                    顯示標註尺寸與誤差
                  </label>
                )}
              </section>
            )}
            <Inspector {...tools} />
            <section>
              <h3>
                <TriangleAlert />
                檢查與警告 {warnings.length}
              </h3>
              {!warnings.length && <p>未發現幾何問題，請核對現場尺寸。</p>}
              {warnings.map((w, i) => (
                <button
                  className={i < issues.length ? 'issue' : 'warn'}
                  key={i}
                  onClick={() => {
                    select(w.refs?.[0] ?? '')
                    tool(w.code === 'NEEDS_CALIBRATION' ? 'scale' : 'select')
                  }}
                >
                  {i >= issues.length && i < issues.length + imported.length ? '匯入時 · ' : ''}
                  {w.message}
                </button>
              ))}
            </section>
          </>
        )}
      </aside>
      </MobileSheet>
    </div>
  )
}
