import type { Room } from './types.gen'

export type RoomType = Room['type']

/** zh-TW room label → room type. Mirrors backend/app/plan/roomtypes.py (order matters). */
const RULES: [string[], RoomType][] = [
  [['主臥', '主人房', '主卧'], 'master_bedroom'],
  [['工作陽台', '工作陽臺', '洗衣', '後陽台'], 'utility'],
  [['陽台', '陽臺', '露台', '露臺', '花台'], 'balcony'],
  [['客廳', '起居'], 'living'],
  [['餐廳', '餐'], 'dining'],
  [['廚房', '廚', '厨'], 'kitchen'],
  [['衛浴', '浴室', '廁所', '化妝室', '衛生間', '盥洗', '浴', '衛', '廁'], 'bathroom'],
  [['玄關', '門廳', '入口'], 'entrance'],
  [['書房', '和室', '工作室', '書'], 'study'],
  [['儲藏', '儲物', '收納', '儲', '更衣'], 'storage'],
  [['走道', '走廊', '過道', '廊'], 'corridor'],
  [['臥', '卧', '房', '孝親'], 'bedroom'],
]

export function roomTypeFor(name: string): RoomType {
  for (const [keys, type] of RULES) if (keys.some((k) => name.includes(k))) return type
  return 'other'
}

export const ROOM_TYPE_LABELS: Record<RoomType, string> = {
  living: '客廳',
  dining: '餐廳',
  kitchen: '廚房',
  bedroom: '臥室',
  master_bedroom: '主臥室',
  bathroom: '衛浴',
  balcony: '陽台',
  entrance: '玄關',
  study: '書房/和室',
  storage: '儲藏室',
  utility: '工作陽台',
  corridor: '走道',
  other: '其他',
}

export const ROOM_NAME_PRESETS = [
  '客廳',
  '餐廳',
  '客廳/餐廳',
  '廚房',
  '主臥室',
  '臥室',
  '次臥',
  '孝親房',
  '書房',
  '和室',
  '衛浴',
  '主臥衛浴',
  '玄關',
  '陽台',
  '工作陽台',
  '儲藏室',
  '更衣室',
  '走道',
]
