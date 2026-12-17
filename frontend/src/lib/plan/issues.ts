/** Output-eligibility checks. Mirrors backend/app/plan/validate.py (sheets/walk need none). */
import type { Issue, PlanV1 } from './types.gen'
import { isSimplePolygon, signedArea } from './geom'
import { pt, wallLength } from './derive'

export const MIN_ROOM_M2 = 0.5

export function scaleConfirmed(plan: PlanV1) {
  const method = plan.source?.scaleMethod ?? plan.scaleConfirmation
  return !plan.extraction?.needsCalibration && (method === 'user_calibration' || method === 'user_area')
}

export function outputIssues(plan: PlanV1): Issue[] {
  const issues: Issue[] = []
  if (plan.extraction?.unitCandidates?.length) {
    issues.push({
      code: 'MULTI_UNIT',
      message: '請先選擇一戶或手動框選後重新辨識。',
    })
  }
  if ((plan.source || plan.walls?.length || plan.rooms?.length) && !scaleConfirmed(plan)) {
    issues.push({
      code: 'NEEDS_CALIBRATION',
      message: '比例尺尚未確認，請以已知長度或室內坪數校正後再輸出。',
    })
  }
  const walls = new Map((plan.walls ?? []).map((w) => [w.id, w]))
  const wallHeight = plan.defaults?.wallHeight ?? 3000
  const byWall = new Map<string, NonNullable<PlanV1['openings']>>()
  for (const o of plan.openings ?? []) {
    const w = walls.get(o.wallId)
    if (!w) continue
    if (o.offset + o.width > wallLength(w) + 0.5) {
      issues.push({ code: 'OPENING_OUT_OF_WALL', message: '門窗超出所在牆的長度。', refs: [o.id, w.id] })
    }
    if (o.sill + o.height > (w.height ?? wallHeight)) {
      issues.push({ code: 'OPENING_TOO_TALL', message: '門窗頂部高於牆高。', refs: [o.id, w.id] })
    }
    if (!byWall.has(o.wallId)) byWall.set(o.wallId, [])
    byWall.get(o.wallId)!.push(o)
  }
  for (const os of byWall.values()) {
    os.sort((a, b) => a.offset - b.offset)
    for (let i = 1; i < os.length; i++) {
      if (os[i].offset < os[i - 1].offset + os[i - 1].width) {
        issues.push({ code: 'OPENING_OVERLAP', message: '同一面牆上的門窗重疊。', refs: [os[i - 1].id, os[i].id] })
      }
    }
  }
  if (!(plan.rooms ?? []).length && (plan.walls ?? []).length) {
    issues.push({ code: 'NO_ROOMS', message: '沒有可輸出的房間。' })
  }
  for (const r of plan.rooms ?? []) {
    const pts = r.polygon.map(pt)
    if (!isSimplePolygon(pts)) {
      issues.push({ code: 'ROOM_NOT_SIMPLE', message: `「${r.name}」的邊界自我交錯。`, refs: [r.id] })
    } else if (Math.abs(signedArea(pts)) / 1e6 < MIN_ROOM_M2) {
      issues.push({ code: 'ROOM_TOO_SMALL', message: `「${r.name}」面積小於 0.5 m²。`, refs: [r.id] })
    }
  }
  return issues
}

/** Issues that block metric outputs (elevations/3D) — all of them, per the plan §2.3. */
export const blocksOutput = (issues: Issue[]) => issues.length > 0
