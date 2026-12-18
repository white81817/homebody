import { usePrimitive, type Primitive } from './lib/furniture/usePrimitive'
import type { FurnitureInstance } from './lib/plan/types.gen'

// Back edge at y=0, matching the model's -Z. The editor keeps the full footprint as the drag target.
const details: Record<Primitive, string> = {
  box: 'M8 8H92V92H8Z',
  // Cloud sofa: two puffed backs. Modular sofa: three armless blocks.
  sofa: 'M3 30Q3 5 26 5Q50 5 50 30Q50 5 74 5Q97 5 97 30H3M13 30V100M87 30V100M50 30V100',
  threeSeat: 'M0 22H100M33 0V100M67 0V100M5 30H28V92H5ZM38 30H62V92H38ZM72 30H95V92H72Z',
  sectional: 'M0 16H100M8 16V56M37 16V56M66 16V100M0 56H66',
  armchair: 'M8 32Q8 5 50 5Q92 5 92 32M0 32H100M20 32V92Q50 100 80 92V32',
  coffee: 'M22 20Q30 4 50 12Q78 0 88 28Q100 50 86 72Q76 98 50 88Q22 98 12 72Q0 50 22 20Z',
  tv: 'M33 0V88M67 0V88M0 88H100M40 94H60',
  table: 'M18 8H82Q94 8 94 20V80Q94 92 82 92H18Q6 92 6 80V20Q6 8 18 8Z',
  stoneTable: 'M6 8H94V92H6ZM20 8L44 92M58 8Q70 50 94 62',
  chair: 'M6 30Q6 4 50 4Q94 4 94 30M14 30Q50 18 86 30V92Q50 98 14 92Z',
  stool: 'M14 56a36 36 0 1 0 72 0a36 36 0 1 0 -72 0M12 16Q50 0 88 16',
  pantry: 'M0 80H100M50 0V80M22 90H78',
  bed: 'M0 5H100M7 10H46V27H7ZM54 10H93V27H54ZM0 38H100M0 46Q50 54 100 46',
  singleBed: 'M0 5H100M18 10H82V27H18ZM0 38H100M0 46Q50 54 100 46',
  drawers: 'M0 78H100M35 88H65',
  wardrobe: 'M0 88H100M25 88V100M50 88V100M75 88V100M6 44H94M20 36V52M40 36V52M60 36V52M80 36V52',
  vanity: 'M22 5H78M22 5V12M78 5V12M0 14H100M58 40H90V62H58Z',
  desk: 'M12 12V88M88 12V88M4 12H20M4 88H20M80 12H96M80 88H96M62 92H78',
  office: 'M15 15Q50 -5 85 15V27H15ZM17 27V85Q50 98 83 85V27M6 32V70M94 32V70',
  shelf: 'M0 12H100M14 6h.1M32 6h.1M50 6h.1M68 6h.1M86 6h.1M33 12V100M67 12V100',
  cabinet: 'M0 80H100M50 0V80M34 89H44M56 89H66',
  shoe: 'M0 90H67M33 90V100M67 0V100M67 20H100M72 30H95V92H72Z',
  counter:
    'M7 19H34V85H7ZM20 7V39M65 14H95V86H65ZM69 50a4 17 0 1 0 8 0a4 17 0 1 0 -8 0M83 50a4 17 0 1 0 8 0a4 17 0 1 0 -8 0',
  island: 'M4 0V100M96 0V100M4 68H96M35 0V68M65 0V68',
  fridge: 'M0 86H100M50 86V100M10 10L90 76M90 10L10 76',
  washer: 'M0 82H100M50 10a31 31 0 1 0 0 62a31 31 0 1 0 0 -62M19 42Q35 25 50 42T81 42M9 91H30',
  toilet: 'M7 5H93V27H7ZM16 27V62a34 34 0 0 0 68 0V27M50 37a23 24 0 1 0 0 48a23 24 0 1 0 0 -48',
  basin: 'M5 28H95M25 64a25 26 0 1 0 50 0a25 26 0 1 0 -50 0M50 32V42',
  shower: 'M0 0L45 45M100 0L55 45M0 100L45 55M100 100L55 55M50 43a7 7 0 1 0 0 14a7 7 0 1 0 0 -14M5 92H45',
  bathtub:
    'M50 4C90 4 98 30 98 50S90 96 50 96S2 70 2 50S10 4 50 4ZM50 16C80 16 86 36 86 50S80 84 50 84S14 64 14 50S20 16 50 16ZM50 27v.1',
  lamp: 'M50 6a44 44 0 1 0 0 88a44 44 0 1 0 0 -88M18 18L82 82M18 82L82 18',
}

export function SymbolLines({ kind }: { kind: Primitive }) {
  return (
    <path
      data-symbol={kind}
      d={details[kind]}
      fill="none"
      strokeLinecap="round"
      strokeLinejoin="round"
      vectorEffect="non-scaling-stroke"
    />
  )
}

export function FurnitureSymbol({ item }: { item: FurnitureInstance }) {
  const kind = usePrimitive(item.catalogId)
  const { w, d } = item.size
  return (
    <g
      pointerEvents="none"
      transform={`translate(${-w / 2} ${-d / 2}) scale(${w / 100} ${d / 100})`}
      strokeWidth={1.3}
    >
      <SymbolLines kind={kind} />
    </g>
  )
}
