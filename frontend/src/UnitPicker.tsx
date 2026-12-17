import { useEffect, useState, useRef, type PointerEvent } from 'react'
import { useCost, useWallet } from './Billing'
import { api, message } from './lib/api'
import type { Crop, ProjectResponse } from './lib/plan/types.gen'

export default function UnitPicker({
  project,
  done,
}: {
  project: ProjectResponse
  done: (project: ProjectResponse) => void
}) {
  const { plan, id } = project
  const { widthPx: width, heightPx: height } = plan.source!
  const candidates = plan.extraction?.unitCandidates ?? []
  const [image, setImage] = useState('')
  const [selected, select] = useState<Crop>()
  const [error, fail] = useState('')
  const [busy, setBusy] = useState(false)
  const start = useRef<{ x: number; y: number }>()
  const controller = useRef<AbortController>()
  const { token, refresh } = useWallet()
  const cost = useCost('floorplan_extract')
  useEffect(() => {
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
      controller.current?.abort()
    }
  }, [id])

  function point(e: PointerEvent<SVGSVGElement>) {
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(e.currentTarget.getScreenCTM()!.inverse())
    return {
      x: Math.max(0, Math.min(width, Math.round(p.x))),
      y: Math.max(0, Math.min(height, Math.round(p.y))),
    }
  }
  function drag(e: PointerEvent<SVGSVGElement>) {
    const a = start.current
    if (!a) return
    const b = point(e)
    select({
      x: Math.min(a.x, b.x),
      y: Math.min(a.y, b.y),
      width: Math.abs(b.x - a.x),
      height: Math.abs(b.y - a.y),
    })
  }
  async function extract() {
    if (!selected || busy || cost.blocked || !selected.width || !selected.height) return
    const { signal } = (controller.current = new AbortController())
    setBusy(true)
    fail('')
    try {
      const result = await api.extract(id, { crop: selected }, signal, token)
      if (result.plan.extraction?.unitCandidates?.length) {
        select(undefined)
        fail('範圍內仍有多戶，請縮小選取範圍。')
      }
      done({ ...project, ...result })
    } catch (e) {
      if (!signal.aborted) fail(message(e))
    } finally {
      setBusy(false)
      refresh()
    }
  }
  return (
    <main className="home">
      <section className="card unit-picker">
        <h2>圖面可能包含多戶</h2>
        <p>請選一戶，或在底圖拖曳框選。確認範圍包含完整外牆後，再重新辨識。</p>
        <svg
          aria-label="框選單戶"
          viewBox={`0 0 ${width} ${height}`}
          onPointerDown={(e) => {
            if (busy) return
            e.currentTarget.setPointerCapture(e.pointerId)
            start.current = point(e)
            select(undefined)
          }}
          onPointerMove={drag}
          onPointerUp={(e) => {
            drag(e)
            start.current = undefined
          }}
          onPointerCancel={() => {
            start.current = undefined
          }}
        >
          {image && <image href={image} width={width} height={height} />}
          {candidates.map(({ bbox, label }, i) => (
            <g key={i} opacity={selected && selected !== bbox ? 0.35 : 1}>
              <rect
                {...bbox}
                fill="#35435711"
                stroke="#354357"
                vectorEffect="non-scaling-stroke"
                strokeWidth={2}
              />
              <text
                x={bbox.x}
                y={bbox.y + height * 0.04}
                fontSize={height * 0.04}
                fill="#222b38"
                paintOrder="stroke"
                stroke="white"
                strokeWidth={3}
              >
                {label}
              </text>
            </g>
          ))}
          {selected && (
            <rect
              {...selected}
              fill="#ee813322"
              stroke="#d05623"
              vectorEffect="non-scaling-stroke"
              strokeWidth={3}
            />
          )}
        </svg>
        <div className="row">
          {candidates.map(({ bbox, label }, i) => (
            <button
              key={i}
              disabled={busy}
              className={selected === bbox ? 'active' : ''}
              aria-pressed={selected === bbox}
              onClick={() => select(bbox)}
            >
              {label}
            </button>
          ))}
        </div>
        {error && <p role="alert">{error}</p>}
        {cost.notice}
        <button
          className="primary"
          disabled={busy || cost.blocked || !selected?.width || !selected.height}
          onClick={extract}
        >
          {busy ? '辨識中…' : '重新辨識框選範圍' + cost.label}
        </button>
        <a href="/">返回專案</a>
      </section>
    </main>
  )
}
