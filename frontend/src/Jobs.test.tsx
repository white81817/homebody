// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, renderHook, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { api } from './lib/api'
import { useJob } from './Jobs'
import ModelView from './ModelView'
const plan = { id: 'project1', name: '測試', meta: { createdAt: '', updatedAt: '' } }
import type { JobResponse } from './lib/plan/types.gen'

vi.mock('./Viewer', () => ({ default: () => <div>平面幾何</div> }))
vi.mock('./AssetViewer', () => ({ default: ({ assetId }: { assetId: string }) => <div>GLB {assetId}</div> }))

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.useRealTimers()
})
const job: JobResponse = {
  id: 'job1',
  kind: 'floorplan_3d',
  status: 'queued',
  createdAt: '',
  updatedAt: '',
  statusUrl: '/jobs/job1',
}

it('resumes a queued job and stops polling after success', async () => {
  vi.useFakeTimers()
  vi.spyOn(api, 'jobs').mockResolvedValue([job])
  const poll = vi
    .spyOn(api, 'job')
    .mockResolvedValueOnce({ ...job, status: 'running' })
    .mockResolvedValueOnce({ ...job, status: 'succeeded' })
  const { result } = renderHook(() => useJob('project1', true))
  await act(async () => {})
  expect(result.current.busy).toBe(true)
  await act(() => vi.advanceTimersByTimeAsync(1200))
  expect(poll).toHaveBeenCalledTimes(1)
  await act(() => vi.advanceTimersByTimeAsync(1200))
  expect(result.current.result?.id).toBe('job1')
  expect(result.current.busy).toBe(false)
  await act(() => vi.advanceTimersByTimeAsync(5000))
  expect(poll).toHaveBeenCalledTimes(2)
})
it('reports terminal job errors and cancels the pending poll on unmount', async () => {
  vi.useFakeTimers()
  vi.spyOn(api, 'jobs').mockResolvedValue([])
  const poll = vi
    .spyOn(api, 'job')
    .mockResolvedValue({ ...job, status: 'failed', error: { code: 'INTERRUPTED', message: '工作中斷' } })
  const { result, unmount } = renderHook(() => useJob('project1', true))
  await act(async () => {})
  const submit = async () => job
  await act(() => result.current.start(submit))
  await act(() => vi.advanceTimersByTimeAsync(1200))
  expect(result.current.busy).toBe(false)
  render(result.current.status)
  expect(screen.getByRole('alert').textContent).toContain('工作中斷')
  await act(() => result.current.start(submit))
  unmount()
  await vi.advanceTimersByTimeAsync(5000)
  expect(poll).toHaveBeenCalledTimes(1)
})
it('prefers the last GLB, toggles back to editable geometry and never commits the model', async () => {
  const asset = { kind: 'glb' as const, sizeBytes: 1, contentType: 'model/gltf-binary', url: '' }
  vi.spyOn(api, 'jobs').mockResolvedValue([
    {
      ...job,
      status: 'succeeded',
      result: {
        assets: [
          { ...asset, id: 'first' },
          { ...asset, id: 'last' },
        ],
      },
    },
  ])
  const tools = { plan, commit: vi.fn(), selection: '', select: vi.fn() }
  render(
    <MemoryRouter>
      <ModelView enabled saved version={2} tools={tools} />
    </MemoryRouter>,
  )
  await screen.findByText('GLB last')
  fireEvent.click(screen.getByText('可編輯幾何'))
  await screen.findByText('平面幾何')
  expect(screen.getByText('可編輯幾何').getAttribute('aria-pressed')).toBe('true')
  fireEvent.click(screen.getByText('AI 3D 模型'))
  await screen.findByText('GLB last')
  expect(tools.commit).not.toHaveBeenCalled()
})
it('keeps geometry available without a GLB and updates the mismatch panel from a free recheck', async () => {
  vi.spyOn(api, 'jobs').mockResolvedValue([{ ...job, status: 'succeeded', result: {} }])
  const check = vi
    .spyOn(api, 'crosscheck')
    .mockResolvedValue({
      toleranceMm: 50,
      tolerancePct: 5,
      compared: 4,
      planVersion: 2,
      unmatchedRooms: ['廚房'],
      warnings: [],
      ok: false,
      mismatches: [
        {
          subject: 'overall',
          source: 'geometry',
          dimension: 'height',
          planMm: 3700,
          modelMm: 3000,
          diffMm: -700,
          diffPct: -18.9,
        },
      ],
    })
  const tools = { plan, commit: vi.fn(), selection: '', select: vi.fn() }
  render(
    <MemoryRouter>
      <ModelView enabled saved version={2} tools={tools} />
    </MemoryRouter>,
  )
  await screen.findByText(/未產生 GLB/)
  await screen.findByText('平面幾何')
  fireEvent.click(screen.getByRole('button', { name: /重新比對/ }))
  await screen.findByText(/-700 mm/)
  expect(check).toHaveBeenCalledWith(tools.plan.id, job.id, undefined)
  expect(screen.getByText(/找不到同名空間/).textContent).toContain('廚房')
})

it('blocks the old GLB, viewer and generation when the plan is empty', async () => {
  vi.spyOn(api, 'jobs').mockResolvedValue([
    {
      ...job,
      status: 'succeeded',
      result: {
        assets: [{ kind: 'glb', id: 'old', sizeBytes: 1, contentType: 'model/gltf-binary', url: '' }],
      },
    },
  ])
  const tools = { plan, commit: vi.fn(), selection: '', select: vi.fn() }
  render(
    <MemoryRouter>
      <ModelView enabled saved version={2} tools={tools} blocked={<p>請先完成校正</p>} />
    </MemoryRouter>,
  )
  await screen.findByText('尺寸比對')
  expect(screen.getByText(/請先畫出牆面/)).toBeTruthy()
  expect(screen.getByRole('button', { name: /AI 高品質/ }).hasAttribute('disabled')).toBe(true)
  expect(screen.queryByText('GLB old')).toBeNull()
  expect(screen.queryByText('平面幾何')).toBeNull()
})
