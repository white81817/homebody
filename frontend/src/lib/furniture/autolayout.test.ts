import { expect, it } from 'vitest'
import { applyLayout, defaultLayout, layoutBlock, layoutError } from './autolayout'
import { ApiError } from '../api'
import { loadSamplePlan } from '../../test/fixtures'
import type { LayoutVariant } from '../plan/types.gen'

it('blocks unconfirmed and empty drafts, selects at most fifty rooms', () => {
  const p = loadSamplePlan()
  expect(layoutBlock(p)).toContain('比例')
  expect(layoutBlock({ ...p, rooms: [] })).toContain('房間')
  p.source!.scaleMethod = 'user_area'
  p.extraction!.needsCalibration = false
  expect(layoutBlock(p)).toBe('')
  p.rooms = Array.from({ length: 54 }, (_, i) => ({ ...p.rooms![0], id: String(i) }))
  const options = defaultLayout(p)
  expect(options.roomIds).toHaveLength(50)
  expect(options.replaceExisting).toBe(false)
})

it('preserves unselected furniture and the original snapshot for undo', () => {
  const f = {
    id: 'old',
    catalogId: 'desk',
    at: { x: 0, y: 0 },
    rotation: 0,
    size: { w: 1100, d: 500, h: 750 },
  }
  const p = { ...loadSamplePlan(), furniture: [f, { ...f, id: 'other' }] }
  const v: LayoutVariant = {
    id: 'a',
    name: '標準配置',
    summary: '',
    perRoom: [],
    warnings: [],
    replacedIds: ['old'],
    furniture: [{ ...f, id: 'new' }],
  }
  expect(applyLayout(p, v, true).furniture?.map((i) => i.id)).toEqual(['other', 'new'])
  expect(applyLayout(p, v, false).furniture?.map((i) => i.id)).toEqual(['old', 'other', 'new'])
  expect(applyLayout(p, { ...v, furniture: [] }, true)).toBe(p)
  expect(p.furniture.map((i) => i.id)).toEqual(['old', 'other'])
})

it.each([
  'INSUFFICIENT_CREDITS',
  'RATE_LIMITED',
  'DAILY_QUOTA',
  'PROJECT_QUOTA',
  'PLAN_EMPTY',
  'SCALE_NOT_CONFIRMED',
  'VERSION_CONFLICT',
  'LAYOUT_TIMEOUT',
])(
  'localizes %s',
  (code) => {
    expect(layoutError(new ApiError('error', 429, code))).toMatch(/[\u4e00-\u9fff]/)
  },
)
