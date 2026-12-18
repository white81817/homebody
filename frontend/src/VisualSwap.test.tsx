// @vitest-environment jsdom
import { afterEach, it, expect, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { readFileSync } from 'node:fs'
import { api } from './lib/api'
import type { PlanV1, CatalogItem } from './lib/plan/types.gen'
import { roomAnchor } from './lib/plan/derive'
import { FurnitureTools } from './Inspector'
import VisualThumb from './VisualThumb'
import { evaluateReplacementFit } from './ReplacePicker'
import RoomFinishes from './RoomFinishes'
import { AppErrorBoundary, isStaleChunkError, attemptChunkReload } from './AppErrorBoundary'

const plan: PlanV1 = JSON.parse(readFileSync('../backend/fixtures/sample_2r2l.expected.json', 'utf8'))
const items: CatalogItem[] = JSON.parse(readFileSync('../backend/fixtures/catalog.json', 'utf8')).map(
  (row: Record<string, unknown>) =>
    Object.fromEntries(
      Object.entries(row).map(([k, v]) => [k.replace(/_([a-z])/g, (_, c) => c.toUpperCase()), v]),
    ),
)
const room = plan.rooms![0]
const [x, y] = roomAnchor(room)
const item = {
  id: 'f1',
  at: { x, y },
  size: { w: 1000, d: 400, h: 800 },
  catalogId: items[0].id,
  rotation: 90,
  color: '#aabbcc',
  material: 'fabric' as const,
}
plan.furniture = [item]
afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  sessionStorage.clear()
})
it('draws the whole catalog locally', () => {
  const { container } = render(
    <>
      {items.map((i) => (
        <VisualThumb key={i.id} item={i} />
      ))}
    </>,
  )
  expect(container.querySelectorAll('svg [data-symbol]')).toHaveLength(items.length)
})
it('checks rotated footprints, exact clearance, swing side and adjacent objects', () => {
  const p: PlanV1 = {
    ...plan,
    rooms: [],
    openings: [],
    walls: [{ id: 'w', kind: 'partition', a: { x: 0, y: 0 }, b: { x: 5000, y: 0 }, thickness: 100 }],
  }
  const fit = (y: number) => evaluateReplacementFit(p, { ...item, at: { x: 1500, y } }, item.size)
  expect(fit(1200)).toBe('fit')
  expect(fit(1199)).toBe('tight')
  expect(fit(549)).toBe('collision')
  p.openings = [
    {
      id: 'd',
      wallId: 'w',
      offset: 1000,
      width: 900,
      height: 2100,
      sill: 0,
      type: 'door',
      swing: { side: 'right', hinge: 'a' },
    },
  ]
  expect(fit(1200)).toBe('collision')
  expect(fit(-1200)).toBe('fit')
  p.furniture = [{ ...item, id: 'f2', at: { x: 1900, y: 3000 }, rotation: 45 }]
  expect(fit(3000)).toBe('collision')
})
it('swaps only the catalog snapshot and restores the original selection', async () => {
  vi.spyOn(api, 'catalog').mockResolvedValue({ items, total: items.length, limit: 200, offset: 0 })
  const commit = vi.fn()
  const tools = { plan, selection: item.id, select: vi.fn(), commit }
  const view = render(<FurnitureTools {...tools} />)
  expect(screen.getByText('圖片清單・原地換款')).toBeTruthy()
  const button = (await screen.findByText(items[1].nameZh)).closest('button')!
  expect(button.textContent).toMatch(/尺寸剛好|走道偏窄|會碰牆／擋門/)
  fireEvent.click(button)
  const next = commit.mock.calls[0][0]
  const c = items[1]
  expect(next.furniture[0]).toEqual({
    ...item,
    label: c.nameZh,
    catalogId: c.id,
    size: { w: c.widthMm, d: c.depthMm, h: c.heightMm },
  })
  view.rerender(<FurnitureTools {...tools} plan={next} />)
  expect(button.getAttribute('aria-pressed')).toBe('true')
  view.rerender(<FurnitureTools {...tools} />)
  expect(button.getAttribute('aria-pressed')).toBe('false')
})
it('merges finishes, copies to every room and reverses one atomic preset', () => {
  const history = [plan]
  const commit = (next: PlanV1) => {
    history.push(next)
    show()
  }
  const current = () => history[history.length - 1]
  const panel = () => <RoomFinishes selection={room.id} plan={current()} commit={commit} />
  const view = render(panel())
  function show() {
    view.rerender(panel())
  }
  const click = (name: string) => fireEvent.click(screen.getByText(name))
  for (const name of ['輕工業明管天花', '人字拼木地板', '系統櫃主牆木作', '套用到全室']) click(name)
  for (const r of current().rooms!)
    expect(r.finishes).toEqual({ ceiling: 'exposed', floor: 'herringbone', wall: 'system_cabinet' })
  click('北歐簡約')
  expect(current().rooms![0].finishes?.wall).toBe('sage_accent')
  expect(current().furniture![0].color).not.toBe(item.color)
  history.pop()
  show()
  expect(current().furniture![0]).toEqual(item)
  expect(current().rooms![0].finishes?.wall).toBe('system_cabinet')
})
it('limits stale chunk reloads and offers recovery for render errors', () => {
  for (const text of [
    'Failed to fetch dynamically imported module',
    'Importing a module script failed',
    'ChunkLoadError',
    'Loading chunk 2',
  ])
    expect(isStaleChunkError(new Error(text))).toBe(true)
  expect(isStaleChunkError('other')).toBe(false)
  sessionStorage.setItem('homebody_chunk_reload_at', String(Date.now()))
  expect(attemptChunkReload()).toBe(false)
  vi.spyOn(console, 'error').mockImplementation(() => {})
  function Crash(): never {
    throw new Error('other')
  }
  const suppress = (event: ErrorEvent) => event.preventDefault()
  window.addEventListener('error', suppress)
  render(
    <AppErrorBoundary>
      <Crash />
    </AppErrorBoundary>,
  )
  window.removeEventListener('error', suppress)
  expect(screen.getByRole('alert').textContent).toContain('頁面剛剛有更新，或載入時發生暫時性錯誤')
  expect(screen.getByText('重新整理頁面')).toBeTruthy()
  expect(screen.getByText('回首頁').getAttribute('href')).toBe('/')
})

it('tracks room selection when the inspector remains mounted', () => {
  const commit = vi.fn()
  const view = render(<RoomFinishes locked plan={plan} selection={room.id} commit={commit} />)
  view.rerender(<RoomFinishes locked plan={plan} selection={plan.rooms![1].id} commit={commit} />)
  fireEvent.click(screen.getByText('平釘簡約天花'))
  const edited = commit.mock.calls[0][0] as PlanV1
  expect(edited.rooms![0].finishes).toBeUndefined()
  expect(edited.rooms![1].finishes?.ceiling).toBe('flat')
})
