import type { PlanV1, RoomFinishes, FurnitureInstance } from './lib/plan/types.gen'
import { pointInPolygon } from './lib/plan/geom'
import { pt } from './lib/plan/derive'

function choice<T extends string>(id: T, label: string, description: string, color: string) {
  return { id, label, description, color }
}
export const finishes = {
  ceiling: [
    choice('flat', '平釘簡約天花', '平整留白，保留空間感', '#fcfaf6'),
    choice('indirect_light', '間接照明燈槽', '暖光沿牆面散開', '#ffe7ae'),
    choice('curved', '圓弧柔化天花', '圓弧銜接牆面', '#f0e3ce'),
    choice('wood_slat', '木格柵／修飾大樑', '木條延伸空間線條', '#bb9065'),
    choice('exposed', '輕工業明管天花', '水泥灰搭配深色管線', '#aaa8a3'),
  ],
  floor: [
    choice('wood_light', '淺原木超耐磨', '自然淺橡木紋', '#dfbd94'),
    choice('herringbone', '人字拼木地板', '交錯排列的細木板', '#c79970'),
    choice('wood_walnut', '深胡桃木地板', '深棕色長木板', '#80543a'),
    choice('tile_beige', '暖米大板磁磚', '寬幅磚面搭配細縫', '#e4d8c6'),
    choice('terrazzo', '磨石子／盤多磨', '灰白底色點綴碎石', '#d4d0c6'),
  ],
  wall: [
    choice('paint_cream', '奶油藝術漆', '溫潤米色牆面', '#efdec4'),
    choice('paint_white', '純白霧面漆', '柔霧白色打底', '#ffffff'),
    choice('slat_wood', '木格柵主牆', '直向木條拉高視線', '#b58b63'),
    choice('stone_slab', '岩板大理石主牆', '淺灰石紋自然延展', '#d8d6d3'),
    choice('system_cabinet', '系統櫃主牆木作', '整面收納搭配開放格', '#ceae89'),
    choice('sage_accent', '鼠尾草綠跳色牆', '柔和灰綠色調', '#97aa91'),
  ],
}
function style<T extends string>(
  id: T,
  label: string,
  description: string,
  ceiling: RoomFinishes['ceiling'],
  floor: RoomFinishes['floor'],
  wall: RoomFinishes['wall'],
  palette: string[],
  materials: NonNullable<FurnitureInstance['material']>[],
) {
  return {
    ...choice(id, label, description, palette[0]),
    finishes: { ceiling, floor, wall },
    palette,
    materials,
  }
}
export const STYLE_PRESETS = [
  style(
    'cream_wabi',
    '奶油侘寂',
    '暖白與亞麻',
    'curved',
    'wood_light',
    'paint_cream',
    ['#e8d8bd', '#c6aa87', '#faf0df'],
    ['fabric', 'wood_light', 'fabric'],
  ),
  style(
    'muji_wood',
    '無印原木',
    '白牆與淺橡木',
    'flat',
    'wood_light',
    'paint_white',
    ['#dbc19b', '#ece1cb', '#c69f70'],
    ['wood_light', 'fabric', 'wood_light'],
  ),
  style(
    'nordic_minimal',
    '北歐簡約',
    '灰綠與暖白',
    'indirect_light',
    'herringbone',
    'sage_accent',
    ['#889f89', '#fff6e7', '#dbb889'],
    ['fabric', 'matte_lacquer', 'wood_light'],
  ),
  style(
    'modern_luxury',
    '現代輕奢',
    '石紋與胡桃木',
    'indirect_light',
    'tile_beige',
    'stone_slab',
    ['#505968', '#82573c', '#dad7d2'],
    ['leather', 'wood_walnut', 'stone'],
  ),
  style(
    'japandi',
    '日系 Japandi',
    '胡桃木與沙色織品',
    'wood_slat',
    'wood_walnut',
    'slat_wood',
    ['#805638', '#d9c3a5', '#b4a28e'],
    ['wood_walnut', 'fabric', 'fabric'],
  ),
]
export function applyRoomFinishes(
  plan: PlanV1,
  roomId: string,
  patch: RoomFinishes,
  applyAll = false,
): PlanV1 {
  return {
    ...plan,
    rooms: plan.rooms?.map((r) =>
      applyAll || r.id === roomId ? { ...r, finishes: { ...r.finishes, ...patch } } : r,
    ),
  }
}
export function applyStylePreset(
  plan: PlanV1,
  presetId: string,
  {
    roomId = '',
    applyAll = !roomId,
    harmonizeFurniture = false,
  }: { roomId?: string; applyAll?: boolean; harmonizeFurniture?: boolean } = {},
) {
  const s = STYLE_PRESETS.find((x) => x.id === presetId)
  if (!s) return plan
  const next = applyRoomFinishes(plan, roomId, s.finishes, applyAll)
  const polygon = plan.rooms?.find((r) => r.id === roomId)?.polygon.map(pt)
  if (harmonizeFurniture)
    next.furniture = plan.furniture?.map((f, i) => {
      if (!applyAll && (!polygon || !pointInPolygon(pt(f.at), polygon))) return f
      const k = i % s.palette.length
      return { ...f, color: s.palette[k], material: s.materials[k] }
    })
  return next
}
