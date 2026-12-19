import { useState, useMemo } from 'react'
import { Download, Printer } from 'lucide-react'
import { planElevations } from './lib/elevation/elevation'
import { elevationSvg } from './lib/elevation/svg'
import { elevationsToDxf } from './lib/elevation/dxf'
import type { PlanV1 } from './lib/plan/types.gen'
import { download } from './lib/api'

export default function Sheets({ plan }: { plan: PlanV1 }) {
  const drawings = useMemo(() => planElevations(plan), [plan])
  const [id, select] = useState('')
  const [all, setAll] = useState(false)
  const [zoom, zoomIn] = useState(false)
  const d = drawings.find((x) => x.id === id) ?? drawings[0]
  if (!d) return <p>沒有可繪製的牆面。</p>
  const opts = { projectName: plan.name, date: new Date().toLocaleDateString('zh-TW') }
  const svg = elevationSvg(d, plan, opts)
  const name = plan.name + '-' + d.title
  return (
    <div className="workarea sheets">
      <div className={zoom ? 'paper expanded' : 'paper'}>
        {(all ? drawings : [d]).map((x) => (
          <img
            key={x.id}
            className={x === d ? 'current' : ''}
            alt={x.title}
            src={
              'data:image/svg+xml;charset=utf-8,' +
              encodeURIComponent(x === d ? svg : elevationSvg(x, plan, opts))
            }
          />
        ))}
      </div>
      <aside>
        <section>
          <h3>立面圖</h3>
          <button onClick={() => zoomIn(!zoom)}>{zoom ? '符合畫面' : '放大檢視'}</button>
          <select
            aria-label="選擇空間"
            value={d.roomId}
            onChange={(e) => select(drawings.find((x) => x.roomId === e.target.value)!.id)}
          >
            {drawings
              .filter((x) => x.letter === 'A')
              .map((x, i) => (
                <option key={x.id} value={x.roomId}>
                  {String(i + 1).padStart(2, '0')} · {x.roomName}
                </option>
              ))}
          </select>
          <div className="row">
            {drawings
              .filter((x) => x.roomId === d.roomId)
              .map((x) => (
                <button key={x.id} className={x === d ? 'active' : ''} onClick={() => select(x.id)}>
                  {x.letter}
                </button>
              ))}
          </div>
          <p>由平面圖上方牆面起，順時針編號。紅色箭頭指向觀看方向。</p>
          <h3>{d.title}</h3>
          <p>
            淨寬 {d.width} × 牆高 {d.height} mm
          </p>
          {d.openings.map((o) => (
            <p key={o.id}>
              {o.label || '門窗'} 底部 {o.sill}・頂部 {o.head}
            </p>
          ))}
          <button className="primary" onClick={() => download(name + '.svg', svg, 'image/svg+xml')}>
            <Download />
            下載本張 SVG
          </button>
        </section>
        <section>
          <label>
            <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> 全部立面（
            {drawings.length} 張）
          </label>
          <div className="row">
            <button
              onClick={() =>
                download(
                  (all ? plan.name : name) + '.dxf',
                  elevationsToDxf(all ? drawings : [d], plan.name),
                  'application/dxf',
                )
              }
            >
              <Download />
              DXF
            </button>
            <button onClick={() => window.print()}>
              <Printer />
              列印 / PDF
            </button>
          </div>
          <p>選擇 A3 橫向、無邊界，另存為 PDF。請以圖面標註尺寸為準。</p>
        </section>
      </aside>
    </div>
  )
}
