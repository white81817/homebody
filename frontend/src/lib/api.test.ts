import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { api, ApiError } from './api'
import { Autosave } from './autosave'
import { loadSamplePlan } from '../test/fixtures'
const fetchMock = vi.fn<typeof fetch>()
const plan = loadSamplePlan()
beforeEach(() => {
  const store = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => store.get(k),
    setItem: (k: string, v: string) => store.set(k, v),
    removeItem: (k: string) => store.delete(k),
  })
  vi.stubGlobal('fetch', fetchMock.mockReset())
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})
it('separates project credentials and never passes them to public routes', async () => {
  for (const id of ['project1', 'project2']) {
    fetchMock.mockResolvedValueOnce(Response.json({ id, editToken: 'edit-' + id, version: 1 }))
    await api.create(id, 'invite')
  }
  fetchMock.mockResolvedValueOnce(new Response('png'))
  await api.image('project1')
  fetchMock.mockResolvedValueOnce(Response.json({}))
  await api.catalog({ q: 'A & B', style: '北歐', category: 'chair', offset: '' })
  const calls = fetchMock.mock.calls
  expect(calls[0][1]?.headers).toMatchObject({ 'X-Access-Code': 'invite' })
  expect(calls[2][0]).toBe('/api/projects/project1/image')
  expect(calls[2][1]?.headers).toEqual({ 'X-Edit-Token': 'edit-project1' })
  expect(calls[3][1]?.headers).toEqual({})
  expect(decodeURIComponent(String(calls[3][0]))).toContain('q=A+&+B&style=北歐&category=chair')
})
it('refuses reads without the project token', async () => {
  await expect(api.project('project1')).rejects.toMatchObject({ status: 401 })
  expect(fetchMock).not.toHaveBeenCalled()
})
it('sends scan bytes with the version and exposes structured conflicts', async () => {
  localStorage.setItem('homebody.token.' + plan.id, 'token')
  fetchMock.mockResolvedValueOnce(
    Response.json(
      { error: { code: 'VERSION_CONFLICT', message: '版本衝突', currentVersion: 4 } },
      { status: 409 },
    ),
  )
  const file = new Blob(['data'])
  await expect(api.scan(plan.id, file, 2, new AbortController().signal)).rejects.toMatchObject({
    currentVersion: 4,
    status: 409,
    code: 'VERSION_CONFLICT',
  })
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/projects/' + plan.id + '/scan?version=2',
    expect.objectContaining({
      method: 'POST',
      body: file,
      headers: { 'Content-Type': 'application/octet-stream', 'X-Edit-Token': 'token' },
    }),
  )
})
it('serializes and coalesces edits during an in-flight PUT', async () => {
  vi.useFakeTimers()
  let release!: () => void
  const first = new Promise<void>((resolve) => {
    release = resolve
  })
  const put = vi.spyOn(api, 'save').mockImplementation(async (_, version) => {
    await first
    return { version: version + 1, issues: [] }
  })
  const save = new Autosave(3, vi.fn())
  save.queue(plan)
  const done = save.flush()
  save.queue({ ...plan, name: 'older' })
  save.queue({ ...plan, name: 'newest' })
  await vi.advanceTimersByTimeAsync(1200)
  expect(put).toHaveBeenCalledTimes(1)
  release()
  await done
  expect(put.mock.calls.map(([p, v]) => [p.name, v])).toEqual([
    [plan.name, 3],
    ['newest', 4],
  ])
  expect(save.dirty).toBe(false)
})
it('pauses on 409, retaining the draft without further writes', async () => {
  const put = vi.spyOn(api, 'save').mockRejectedValue(new ApiError('衝突', 409, 'VERSION_CONFLICT', 4))
  const notify = vi.fn()
  const save = new Autosave(3, notify)
  save.queue(plan)
  await save.flush()
  save.queue({ ...plan, name: 'changed' })
  await save.flush()
  expect(save.dirty).toBe(true)
  expect(put).toHaveBeenCalledTimes(1)
  expect(notify).toHaveBeenLastCalledWith({ status: 'conflict', error: '衝突' })
})
it('retries a transient failure with the last acknowledged version', async () => {
  const put = vi
    .spyOn(api, 'save')
    .mockRejectedValueOnce(new Error())
    .mockResolvedValue({ version: 4, issues: [] })
  const save = new Autosave(3, vi.fn())
  save.queue(plan)
  await save.flush()
  await save.flush()
  expect(put.mock.calls.map((c) => c[1])).toEqual([3, 3])
  expect(save.dirty).toBe(false)
})
