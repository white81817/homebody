// @vitest-environment jsdom
import { expect, it, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { readFileSync } from 'node:fs'
import type { PlanV1 } from './lib/plan/types.gen'
import Inspector from './Inspector'

it('commits appearance edits to the selected instance only and restores its defaults', async () => {
  const plan: PlanV1 = JSON.parse(readFileSync('../backend/fixtures/sample_2r2l.expected.json', 'utf8'))
  const sofa = {
    id: 'f1',
    catalogId: 'sofa-2',
    at: { x: 0, y: 0 },
    rotation: 0,
    size: { w: 1700, d: 950, h: 780 },
  }
  plan.furniture = [sofa, { ...sofa, id: 'f2' }]
  const user = userEvent.setup()
  const commit = vi.fn((next: PlanV1) => view.rerender(<Inspector {...tools} plan={next} />))
  const tools = { plan, commit, selection: 'f1', select: vi.fn() }
  const view = render(<Inspector {...tools} />)
  const latest = () => commit.mock.calls.at(-1)![0].furniture!
  const swatch = screen.getByRole('button', { name: '焦糖棕' })
  await user.click(swatch)
  expect(swatch.getAttribute('aria-pressed')).toBe('true')
  await user.click(screen.getByText('皮革'))
  expect(latest()[0]).toEqual({ ...sofa, color: '#A46B43', material: 'leather' })
  expect(latest()[1]).toBe(plan.furniture[1])
  expect(plan.furniture[0]).not.toHaveProperty('color')
  fireEvent.change(screen.getByLabelText('自訂顏色'), { target: { value: '#123abc' } })
  expect(latest()[0].color).toBe('#123abc')
  await user.click(screen.getByText('皮革'))
  expect(latest()[0]).not.toHaveProperty('material')
  await user.click(screen.getByText('淺原木'))
  await user.click(screen.getByText('恢復預設'))
  expect(latest()).toStrictEqual(plan.furniture)
  expect(commit).toHaveBeenCalledTimes(6)
  view.unmount()
})
