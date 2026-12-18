// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import PlannerDrawer from './PlannerDrawer'
import { auditPlan } from './SpatialAudit'
import { api } from './lib/api'
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})
it('從需求套用配置並選取、調整動線問題', async () => {
  const plan = {
    id: 'test',
    name: '家',
    meta: { createdAt: '', updatedAt: '' },
    furniture: [
      { id: 'a', catalogId: 'desk', at: { x: 0, y: 0 }, rotation: 0, size: { w: 1200, d: 600, h: 700 } },
    ],
  }
  const fixed = { ...plan, furniture: [] }
  const audit = auditPlan(plan)
  const props = { plan, audit, commit: vi.fn(), select: vi.fn(), close: vi.fn() }
  const chat = vi.spyOn(api, 'plannerChat').mockResolvedValue({
    reply: '試試看',
    proposals: [
      {
        id: 'a',
        title: '親子配置',
        summary: '留出遊戲空間',
        styleTag: '原木',
        plan: fixed,
        auditSummary: auditPlan(fixed),
      },
    ],
  })
  vi.spyOn(api, 'plannerAutofix').mockResolvedValue({
    plan: fixed,
    changes: ['已調整書桌'],
    summary: '完成',
    audit: auditPlan(fixed),
  })
  const view = render(<PlannerDrawer {...props} open={false} />)
  view.rerender(<PlannerDrawer {...props} open />)
  fireEvent.click(screen.getByText(/兩大一小/))
  expect(chat).toHaveBeenCalledOnce()
  fireEvent.click(await screen.findByText('預覽套用'))
  expect(props.commit).toHaveBeenCalledWith(fixed)
  fireEvent.click(screen.getByText('動線健檢'))
  fireEvent.click(screen.getByText('家具超出可用範圍'))
  expect(props.select).toHaveBeenCalledWith('a')
  fireEvent.click(screen.getByText('一鍵幫我順一下'))
  await waitFor(() => expect(props.commit).toHaveBeenCalledTimes(2))
})

it('依毫米間距評分，地毯可放在沙發下方', () => {
  const room = {
    id: 'r',
    name: '客廳',
    type: 'living' as const,
    polygon: [
      { x: 0, y: 0 },
      { x: 6000, y: 0 },
      { x: 6000, y: 4000 },
      { x: 0, y: 4000 },
    ],
  }
  const item = (id: string, x: number) => ({
    id,
    catalogId: id,
    at: { x, y: 1800 },
    size: { w: 500, d: 500, h: 300 },
    rotation: 0,
  })
  const plan = {
    id: 'test',
    name: '家',
    meta: { createdAt: '', updatedAt: '' },
    rooms: [room],
    furniture: [item('sofa-2', 1000), item('rug-large', 1000), item('tv-low', 2099)],
  }
  expect(auditPlan(plan).score).toBe(86)
  plan.furniture[2].at.x++
  expect(auditPlan(plan).issues.map((i) => i.code)).toEqual(['tv_distance'])
  plan.furniture[2].at.x = 1000
  expect(auditPlan(plan).criticalCount).toBe(1)
})
