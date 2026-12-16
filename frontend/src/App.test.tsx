// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Homebody } from './App'
import { api } from './lib/api'
import { Blob } from 'node:buffer'
import { readFileSync } from 'node:fs'
import type { PlanV1 } from './lib/plan/types.gen'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()

  history.replaceState(null, '', '/')
})

// Point the same DOM flow at a local mock-only FastAPI server during integration runs.
class MapStorage {
  private data = new Map<string, string>()
  getItem(key: string) {
    return this.data.get(key) ?? null
  }
  setItem(key: string, value: string) {
    this.data.set(key, value)
  }
  removeItem(key: string) {
    this.data.delete(key)
  }
}
function connect(base = Number(process.env.HOMEBODY_TEST_PORT)) {
  // jsdom signals and Node fetch use different branded Web IDL objects.
  vi.stubGlobal(
    'Request',
    class extends Request {
      constructor(url: RequestInfo | URL, init?: RequestInit) {
        super(url, { ...init, signal: undefined })
      }
    },
  )
  vi.stubGlobal('Blob', Blob)
  const nativeFetch = globalThis.fetch
  vi.stubGlobal('localStorage', new MapStorage())
  const original: PlanV1 = JSON.parse(readFileSync('../backend/fixtures/sample_2r2l.expected.json', 'utf8'))
  let saved: PlanV1 = { id: original.id, name: original.name, meta: original.meta }
  let version = 1
  vi.stubGlobal('fetch', async (path: string, opts: RequestInit = {}) => {
    if (path.endsWith('.png')) {
      if (base) {
        const html = await (await nativeFetch('http://127.0.0.1:' + base)).text()
        const js = html.match(/src="(\/assets\/index-.*?\.js)"/)![1]
        const entry = await (await nativeFetch('http://127.0.0.1:' + base + js)).text()
        return nativeFetch('http://127.0.0.1:' + base + entry.match(/\/assets\/sample_2r2l-[\w-]+\.png/)![0])
      }
      return new Response('image')
    }
    if (base) return nativeFetch('http://127.0.0.1:' + base + path, { ...opts, signal: undefined })
    if (path.endsWith('/jobs')) return Response.json([])
    if (path === '/api/config')
      return Response.json({
        provider: 'mock',
        reconstruction: {
          enabled: true,
          provider: 'mock',
          videoSupported: false,
          maxImages: 12,
          maxUploadBytes: 1e7,
        },
        extractionEnabled: true,
        limits: { maxUploadBytes: 1e6 },
      })
    if (path === '/api/projects') return Response.json({ id: saved.id, editToken: 'demo', version })
    if (path.endsWith('/image')) return opts.method === 'PUT' ? Response.json({}) : new Response('image')
    if (path.endsWith('/extract')) return Response.json({ plan: original, issues: [] })
    if (path.startsWith('/api/catalog'))
      return Response.json({
        items: [
          { id: 'shelf', nameOriginal: 'KALLAX', widthMm: 770, heightMm: 770, depthMm: 390, price: 500 },
        ],
        total: 1,
      })
    if (opts.method === 'PUT') {
      const data = JSON.parse(String(opts.body))
      if (data.version !== version) return Response.json({ error: {} }, { status: 409 })
      saved = data.plan
      return Response.json({ version: ++version, issues: [] })
    }
    return Response.json({ id: saved.id, plan: saved, name: saved.name, version, issues: [] })
  })
  URL.createObjectURL = () => 'blob:test'
  URL.revokeObjectURL = () => {}
  return original
}

it('creates a mock project, edits a room, places furniture and reads the saved result back', async () => {
  connect()
  expect((await api.config()).provider).toBe('mock')
  const user = userEvent.setup()
  const { container } = render(<Homebody />)
  const button = (name: string) => screen.findByRole('button', { name })
  await user.click(await button('體驗範例'))
  await user.click(await button('使用範例平面圖 · 0 點'))
  await button('已儲存')
  await waitFor(() => expect(container.querySelector('image')?.getAttribute('href')).toBe('blob:test'))
  const id = location.pathname.split('/')[2]
  // jsdom has no SVG coordinate transforms. Simulate one screen pixel per mm.
  const svg = container.querySelector<SVGSVGElement>('.plan')!
  svg.getScreenCTM = () => ({ inverse: () => ({}) }) as DOMMatrix
  svg.setPointerCapture = vi.fn()
  vi.stubGlobal('PointerEvent', MouseEvent)
  vi.stubGlobal(
    'DOMPoint',
    class {
      constructor(
        public x: number,
        public y: number,
      ) {}
      matrixTransform() {
        return this
      }
    },
  )
  function drag(el: Element, x: number, y: number, x2: number, y2: number) {
    fireEvent.pointerDown(el, { clientX: x, clientY: y })
    fireEvent.pointerMove(svg, { clientX: x2, clientY: y2 })
    fireEvent.pointerUp(svg, { clientX: x2, clientY: y2 })
  }
  await user.click(await button('校正比例'))
  drag(svg, 0, 0, 3600, 0)
  await user.type(screen.getByLabelText('實際長度（mm）'), '3600')
  await user.click(await button('套用比例'))
  await screen.findByText(/手動校正/)
  const nodes = svg.querySelectorAll('[data-kind=node]')
  const node = Array.from(nodes).find((n) => n.getAttribute('cx') === '0' && n.getAttribute('cy') === '0')!
  drag(node, 0, 0, -300, 0)
  expect(svg.querySelector('[data-node="[-300,0]"]')).toBeTruthy()
  await user.click(screen.getByTitle('復原'))
  const n = svg.querySelectorAll('[data-kind=wall]').length
  await user.click(await button('畫牆'))
  drag(svg, 0, 2400, 3600, 2400)
  expect(svg.querySelectorAll('[data-kind=wall]').length).toBeGreaterThan(n)
  await user.click(screen.getByTitle('復原'))
  await user.click(await button('門窗'))
  fireEvent.pointerDown(svg, { clientX: 0, clientY: 1600 })
  expect(svg.querySelectorAll('[data-kind=opening]')).toHaveLength(12)
  drag(svg.querySelectorAll('[data-kind=opening]')[11], 0, 1600, 0, 2200)
  expect((screen.getByLabelText('距牆起點') as HTMLInputElement).value).toBe('1750')
  await user.click(await button('刪除門窗'))
  await user.click(await button('選取'))
  fireEvent.pointerDown(svg, { clientX: 0, clientY: 0 })
  await user.click(await screen.findByRole('button', { name: /主臥室/ }))
  const name = screen.getByLabelText('名稱')
  await user.clear(name)
  await user.type(name, '我的臥室{Enter}')
  await user.click(await button('家具'))
  const article = await screen.findAllByRole('article')
  await user.click(within(article[0]).getByRole('button'))
  await user.click(screen.getByTitle('順時針旋轉'))
  await user.click(await button('立即儲存'))
  await button('已儲存')
  const { plan } = await api.project(id)
  expect(plan.source?.scaleMethod).toBe('user_calibration')
  expect(plan.openings).toHaveLength(11)
  expect(plan.furniture?.[0].rotation).toBe(15)
  expect(plan.rooms?.some((r) => r.name === '我的臥室')).toBe(true)
  await user.click(screen.getByText('立面圖'))
  const img = await screen.findByRole('img', { name: /立面 A/ })
  const xml = decodeURIComponent(img.getAttribute('src')!.split(',')[1])
  const sheet = new DOMParser().parseFromString(xml, 'image/svg+xml')
  expect(sheet.querySelector('parsererror')).toBeNull()
  expect(sheet.querySelector('.keyplan')).toBeTruthy()
  await user.click(screen.getByRole('checkbox'))
  expect(container.querySelectorAll('.paper img').length).toBeGreaterThanOrEqual(28)
  await api.remove(id)
}, 10000)

it('opens a completed photo draft in the editor, persists its provenance and exposes elevations', async () => {
  const original = connect(0)
  const user = userEvent.setup()
  const { container } = render(<Homebody />)
  await user.click(await screen.findByRole('link', { name: /用照片.*建立 3D/ }))
  await user.type(await screen.findByLabelText('專案名稱'), '我的租屋處')
  await user.click(screen.getByRole('button', { name: '建立專案' }))
  await screen.findByRole('heading', { name: /用照片.*建立 3D/ })
  const id = location.pathname.split('/')[2]
  const job = { kind: 'photos_3d' as const, id: 'job1', createdAt: '', updatedAt: '', statusUrl: '' }
  const plan: PlanV1 = {
    ...original,
    id,
    source: null,
    extraction: null,
    scan: { format: 'photos', approximate: true, warnings: [{ code: 'DEMO_RESULT', message: '示範' }] },
    reconstruction: {
      jobId: job.id,
      input: 'photos',
      provider: 'mock',
      model: 'mock',
      at: new Date().toISOString(),
      frameCount: 2,
      confidence: 0.62,
      estimatedErrorMm: 150,
      blender: 'stored',
    },
  }
  const submit = vi.spyOn(api, 'reconstruct').mockResolvedValue({ ...job, status: 'queued' })
  vi.spyOn(api, 'job').mockResolvedValue({ ...job, status: 'succeeded', result: { plan } })
  const files = [
    new File(['a'], 'a.jpg', { type: 'image/jpeg' }),
    new File(['b'], 'b.jpg', { type: 'image/jpeg' }),
  ]
  await user.upload(container.querySelector<HTMLInputElement>('input[type=file]')!, files)
  await user.click(await screen.findByRole('button', { name: '開始重建 · 0 點' }))
  await screen.findByText(/排入佇列/)
  expect(submit).toHaveBeenCalledWith(id, files, '', undefined)
  await screen.findByText(/DEMO_RESULT/, {}, { timeout: 3000 })
  await screen.findByRole('button', { name: '已儲存' })
  expect((await api.project(id)).plan.reconstruction?.frameCount).toBe(2)
  expect(location.pathname).toMatch(/\/edit$/)
  await user.click(screen.getByText('立面圖'))
  await screen.findByRole('img', { name: /立面 A/ })
  await api.remove(id)
}, 10000)
