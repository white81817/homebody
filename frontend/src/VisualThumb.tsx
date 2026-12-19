import { SymbolLines } from './FurnitureSymbol'
import { primitiveFor } from './lib/furniture/usePrimitive'
import type { CatalogItem } from './lib/plan/types.gen'
import { finishes } from './StylePresets'

export default function VisualThumb({ item }: { item: CatalogItem }) {
  const kind = primitiveFor(item.model)
  const params = item.model.kind === 'parametric' ? item.model.params : undefined
  const tone = String(params?.color ?? '')
  const color = /^#[\da-f]{6}$/i.test(tone)
    ? tone
    : /bed|sofa|seat|chair/i.test(kind)
      ? '#b0bdad'
      : /sink|washer|toilet|tub|fridge/i.test(kind)
        ? '#e2e7ea'
        : '#dfb689'
  const w = Math.min(70, (62 * item.widthMm) / item.depthMm),
    d = Math.min(62, (70 * item.depthMm) / item.widthMm)
  const legs = /^(desk|table|coffee|chair|office|bench|stool)$/.test(item.category)
  const seat = /^(sofa|chair|office|lounge|bed)$/.test(item.category)
  const storage = /^(cabinet|wardrobe|fridge|dresser|bookshelf|shoe|tv)$/.test(item.category)
  const height = Math.min(26, (38 * item.heightMm) / Math.max(item.widthMm, item.depthMm))
  const h = legs ? 4 : seat ? height * 0.6 : height
  const front = `translate(${-d * 0.54} ${d * 0.44}) skewY(14.574)`
  const side = `M${w} ${w * 0.26}l${-d * 0.54} ${d * 0.44}v${h}l${d * 0.54} ${-d * 0.44}Z`
  return (
    <svg className="visual-thumb" viewBox="0 0 120 86" aria-hidden="true">
      <ellipse cx="60" cy="65" rx="44" ry="9" fill="#3b4553" opacity=".09" />
      <g transform={`translate(${60 - w * 0.5 + d * 0.27} ${43 - h / 2 - w * 0.13 - d * 0.22})`} fill={color}>
        {legs &&
          [0.08, 0.92].flatMap((x) =>
            [0.1, 0.9].map((y) => (
              <rect
                key={x + '-' + y}
                x={w * x - d * 0.54 * y - 1.6}
                y={w * 0.26 * x + d * 0.44 * y}
                width="3.2"
                height={height}
                rx="1"
                fill="#76513b"
              />
            )),
          )}
        <path d={side} />
        <path d={side} fill="#38271f" opacity=".32" />
        <g transform={front}>
          <rect width={w} height={h} />
          <rect width={w} height={h} fill="#41281c" opacity=".14" />
          {storage &&
            Array.from({ length: Number(params?.doors) || 3 }, (_, i) => (
              <rect
                key={i}
                x={(i * w) / (Number(params?.doors) || 3)}
                width={w / (Number(params?.doors) || 3)}
                height={h}
                stroke="#6f5641"
                strokeWidth=".8"
              />
            ))}
        </g>
        <g
          transform={`matrix(1 .26 -.54 .44 0 0) scale(${w / 100} ${d / 100})`}
          stroke="#56493c"
          strokeWidth="1.2"
        >
          <rect width="100" height="100" rx="4" />
          <SymbolLines kind={kind} />
        </g>
        {seat && (
          <g transform="skewY(14.574)">
            <rect y={-height * 0.45} width={w} height={height * 0.45 + 3} rx="3" stroke="#574e42" />
            <path d={`M3 ${2 - height * 0.45}H${w - 3}`} stroke="white" opacity=".7" />
          </g>
        )}
      </g>
    </svg>
  )
}
const paths: Record<string, string> = {
  wood_light: 'M0 44H120M0 54H120M30 34V44M80 44V54M48 54V65',
  wood_walnut: 'M0 40H120M0 48H120M0 56H120M40 40V48M90 48V56',
  tile_beige: 'M0 46H120M36 34L17 64M84 34L103 64',
  stone_slab: 'M23 0L38 13L36 16L62 40M75 0L99 29L114 36',
  system_cabinet: 'M20 0V38M40 0V38M80 0V38M100 0V38M0 11H120M40 26H80',
  flat: 'M12 10H108',
  indirect_light: 'M4 6H116M15 10H105',
  curved: 'M7 23Q7 6 24 6H96Q113 6 113 23',
  exposed: 'M0 5H85L92 11H120M20 0V11H69',
}
export function FinishThumb({ option }: { option: { id: string; color: string; palette?: string[] } }) {
  const { id, color, palette } = option
  const floor = finishes.floor.some((x) => x.id === id)
  const ceiling = finishes.ceiling.some((x) => x.id === id)
  return (
    <svg className="finish-thumb" viewBox="0 0 120 64" aria-hidden="true">
      <rect width="120" height="64" fill={floor || ceiling ? '#d9d1c6' : color} />
      <path d="M0 0H120L105 13H15Z" fill={ceiling ? color : '#fffaf3'} />
      <path d="M0 0L15 13V35L0 64ZM120 0L105 13V35L120 64Z" fill="#443221" opacity=".15" />
      <path d="M0 64L15 35H105L120 64Z" fill={floor ? color : (palette?.[2] ?? '#be9975')} />
      <path
        d={paths[id]}
        fill="none"
        stroke={id === 'indirect_light' ? 'white' : '#534333'}
        opacity=".65"
        strokeWidth={ceiling ? 3 : 1}
      />
      {Array.from({ length: 22 }, (_, i) => (
        <g key={i}>
          {id === 'terrazzo' && (
            <circle
              cx={12 + i * 4.6}
              cy={39 + ((i * 17) % 23)}
              r={1 + (i % 2)}
              fill={i % 2 ? 'white' : '#695447'}
            />
          )}
          {id === 'herringbone' && (
            <path
              d={`M${(i % 6) * 22} ${36 + Math.floor(i / 6) * 8}l11 8 11 -8`}
              stroke="#866446"
              fill="none"
            />
          )}
          {(id === 'wood_slat' || id === 'slat_wood') && (
            <path
              d={id === 'wood_slat' ? `M${i * 6} 0L${15 + i * 4.4} 13` : `M${15 + i * 4.3} 13v22`}
              stroke="#714727"
              strokeWidth="2"
            />
          )}
        </g>
      ))}
      {!floor && (
        <g>
          <rect x="31" y="26" width="58" height="17" rx="5" fill={palette?.[1] ?? '#88786a'} />
          <rect x="27" y="35" width="66" height="12" rx="4" fill={palette?.[2] ?? '#faf4ea'} />
          <rect x="38" y="29" width="12" height="10" rx="2" fill={palette?.[0] ?? '#afa48d'} />
        </g>
      )}
    </svg>
  )
}
