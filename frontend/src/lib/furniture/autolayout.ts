import type { LayoutRequest, LayoutVariant, PlanV1 } from '../plan/types.gen'
import { scaleConfirmed } from '../plan/issues'
import { ApiError, message } from '../api'

export function layoutBlock(plan: PlanV1) {
  if (!plan.rooms?.length) return '請先在平面圖建立房間。'
  if (plan.extraction?.unitCandidates?.length) return '請先框選單一戶型並重新辨識。'
  if (!scaleConfirmed(plan)) return '請先以已知長度或室內坪數確認比例。'
  return ''
}

export function defaultLayout(plan: PlanV1): LayoutRequest {
  return {
    household: 'couple',
    style: 'modern',
    budgetTier: 'mid',
    needs: {
      wfhDesk: false,
      diningSeats: 4,
      storage: 'normal',
      guestBed: false,
      kidsRoom: false,
    },
    roomIds: plan.rooms?.slice(0, 50).map((r) => r.id),
    variants: 3,
    replaceExisting: false,
  }
}

export function applyLayout(plan: PlanV1, variant: LayoutVariant, replace = false): PlanV1 {
  if (!variant.furniture.length) return plan
  const removed = new Set(replace ? variant.replacedIds : [])
  return {
    ...plan,
    furniture: [...(plan.furniture ?? []).filter((f) => !removed.has(f.id)), ...variant.furniture],
  }
}

export function layoutError(e: unknown) {
  const messages: Record<string, string> = {
    SCALE_NOT_CONFIRMED: '請先確認比例並儲存平面圖。',
    PLAN_EMPTY: '請先建立房間並儲存平面圖。',
    RATE_LIMITED: 'AI 功能使用過於頻繁，請稍後再試。',
    DAILY_QUOTA: '今日自動配置額度已用完，請明天再試。',
    INSUFFICIENT_CREDITS: '點數不足，請先儲值再試。',
    PROJECT_QUOTA: '此專案的自動配置次數已達上限，請手動調整家具。',
    MULTI_UNIT: '請先框選單一戶型並重新辨識。',
    INVALID_ROOM_IDS: '房間清單已變更，請重新選擇房間。',
    VERSION_CONFLICT: '平面圖已在其他地方更新，請重新載入後再試。',
    IDEMPOTENCY_CONFLICT: '上一個配置請求仍在處理中，請稍後再試。',
    BUSY: '自動配置需求較多，請稍後再試。',
    LAYOUT_TIMEOUT: '自動配置逾時，請稍後再試。',
    EXTRACTION_DISABLED: 'AI 自動配置暫停服務中，請先手動配置家具。',
  }
  return e instanceof ApiError ? (messages[e.code] ?? message(e)) : message(e)
}

export function layoutViewBox(plan: PlanV1) {
  const points = (plan.rooms ?? []).flatMap((room) => room.polygon)
  const xs = points.map((p) => p.x),
    ys = points.map((p) => p.y)
  const x = Math.min(...xs) - 400,
    y = Math.min(...ys) - 400
  return [x, y, Math.max(...xs) - x + 400, Math.max(...ys) - y + 400].join(' ')
}
