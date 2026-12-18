// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Homebody } from './App'
import { api, ApiError } from './lib/api'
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
    if (path.endsWith('/autolayout')) {
      const body = JSON.parse(String(opts.body))
      const item = {
        id: 'a',
        catalogId: 'bookcase',
        label: '書櫃',
        rotation: 0,
        size: { w: 800, h: 1800, d: 300 },
        at: { x: 1300, y: 1400 },
      }
      return Response.json({
        version,
        provider: 'mock',
        skippedRooms: [],
        variants: ['標準配置', '收納加強'].map((name, i) => ({
          name,
          id: String(i),
          summary: '預覽',
          warnings: [{ code: 'ITEM_DROPPED' as const, message: '略過一件' }],
          furniture: body.replaceExisting
            ? [{ ...item, id: 'c' }]
            : [item, { ...item, id: 'b', at: { x: 2500, y: 1500 } }],
          perRoom: [],
          replacedIds: body.replaceExisting ? ['a', 'b'] : [],
        })),
      })
    }
    if (path === '/api/catalog/bookcase')
      return Response.json({ model: { kind: 'parametric', primitive: 'shelf' } })
    if (path.startsWith('/api/catalog'))
      return Response.json({
        items: [
          {
            id: 'bookcase',
            nameZh: '書櫃',
            roomGroup: '書房',
            styleTags: [],
            widthMm: 800,
            heightMm: 1800,
            depthMm: 300,
            model: { kind: 'parametric', primitive: 'shelf' },
          },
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
  const sampleButton = await button('使用範例平面圖 · 0 點')
  await waitFor(() => expect(sampleButton.hasAttribute('disabled')).toBe(false))
  await user.click(sampleButton)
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
  await user.click(screen.getByTitle(/^復原 /))
  const n = svg.querySelectorAll('[data-kind=wall]').length
  await user.click(await button('畫牆'))
  drag(svg, 0, 2400, 3600, 2400)
  expect(svg.querySelectorAll('[data-kind=wall]').length).toBeGreaterThan(n)
  await user.click(screen.getByTitle(/^復原 /))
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
  await waitFor(() =>
    expect(container.querySelector('.plan [data-symbol]:not([data-symbol="box"])')).toBeTruthy(),
  )
  await user.click(screen.getByTitle('順時針旋轉 (R)'))
  const items = () => svg.querySelectorAll('[data-kind=item]')
  const transform = () => items()[items().length - 1].parentElement?.getAttribute('transform')
  const original = transform()
  const modifier = /Mac/i.test(navigator.platform || navigator.userAgent) ? { metaKey: true } : { ctrlKey: true }
  fireEvent.keyDown(window, { key: 'd', ...modifier })
  expect(items()).toHaveLength(2)
  const copy = transform()
  expect(copy).not.toBe(original)
  await user.keyboard('r{ArrowRight}')
  expect(transform()).toContain('rotate(30)')
  const moved = transform()
  await user.keyboard('{Delete}')
  expect(items()).toHaveLength(1)
  fireEvent.keyDown(window, { key: 'z', ...modifier })
  expect(transform()).toBe(moved)
  for (let i = 0; i < 3; i++) fireEvent.keyDown(window, { key: 'z', ...modifier })
  expect(items()).toHaveLength(1)
  expect(transform()).toBe(original)
  fireEvent.pointerDown(items()[0])
  const depth = screen.getByLabelText('深度')
  await user.clear(depth)
  await user.type(depth, '640{Enter}')
  expect(svg.querySelector('[data-kind=item]')?.getAttribute('height')).toBe('640')
  await user.click(await button('立即儲存'))
  await button('已儲存')
  const { plan } = await api.project(id)
  expect(plan.source?.scaleMethod).toBe('user_calibration')
  expect(plan.openings).toHaveLength(11)
  expect(plan.furniture?.[0].rotation).toBe(15)
  expect(plan.furniture?.[0].size.d).toBe(640)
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
  await user.type(screen.getByLabelText('室內坪數'), '20')
  await user.click(screen.getByText('確認輸入坪數'))
  await user.click(screen.getByText('立面圖'))
  await screen.findByRole('img', { name: /立面 A/ })
  await api.remove(id)
}, 10000)

it('requires explicit unit selection, supports reverse drag, then reviews dashed walls', async () => {
  const plan = connect(0)
  const user = userEvent.setup()
  const bbox = { x: 20, y: 50, width: 350, height: 550 }
  const units = [
    { label: 'A1', bbox },
    { label: 'A2', bbox: { ...bbox, x: 500 } },
  ]
  const extraction = plan.extraction!
  const multi = { ...plan, extraction: { ...extraction, unitCandidates: units } }
  const wall = plan.walls![0]
  const result = {
    warnings: [],
    needsCalibration: true,
    cached: false,
    replayed: false,
    issues: [],
    plan: {
      ...plan,
      walls: [{ ...wall, style: 'dashed' as const, needsReview: true }, ...plan.walls!.slice(1)],
      extraction: {
        ...extraction,
        scaleSuggestion: { label: '室內坪數 20坪', areaM2: 66.1157, mmPerPx: 10, impliedInteriorM2: 66.1157 },
        warnings: [
          { code: 'DASHED_PARTITIONS_REVIEW' as const, message: '虛線隔間待確認', refs: [wall.id] },
          { code: 'ROOM_NOT_SPLIT' as const, message: '房間未分割', refs: ['r1'] },
        ],
      },
    },
  }
  const extract = vi
    .spyOn(api, 'extract')
    .mockResolvedValueOnce({ ...result, plan: multi })
    .mockResolvedValueOnce({ ...result, plan: multi })
    .mockResolvedValue(result)
  const save = vi.spyOn(api, 'save')
  const { container } = render(<Homebody />)
  await user.click(await screen.findByText('體驗範例'))
  await user.click(await screen.findByText('使用範例平面圖 · 0 點'))
  const submit = await screen.findByRole('button', { name: /重新辨識框選/ })
  expect(submit.hasAttribute('disabled')).toBe(true)
  expect(save).not.toHaveBeenCalled()
  await user.click(screen.getByRole('button', { name: 'A1' }))
  await user.click(submit)
  expect(extract.mock.calls[1][1]).toEqual({ crop: bbox })
  await screen.findByText(/範圍內仍有多戶/)
  const svg = screen.getByLabelText('框選單戶') as unknown as SVGSVGElement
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
  fireEvent.pointerDown(svg, { clientX: 900, clientY: 800 })
  fireEvent.pointerUp(svg, { clientX: 400, clientY: 30 })
  await user.click(submit)
  expect(extract.mock.calls[2][1]).toEqual({ crop: { x: 400, y: 30, width: 500, height: 770 } })
  await screen.findByText(/房間未分割/)
  const dashed = () => container.querySelector('.plan [data-kind=wall][stroke-dasharray]')
  expect(dashed()).toBeTruthy()
  await user.click(screen.getByText(/虛線隔間待確認/))
  await user.click(screen.getByText('確認虛線隔間'))
  expect(dashed()).toBeNull()
  expect(screen.queryByText(/虛線隔間待確認/)).toBeNull()
  await user.click(screen.getByTitle(/^復原 /))
  await user.click(screen.getByText('刪除牆與門窗'))
  expect(dashed()).toBeNull()
  await user.click(screen.getByTitle(/^復原 /))
  await user.click(screen.getByText('立面圖'))
  await screen.findByText(/比例尺尚未確認/)
  await user.click(screen.getByText('回到平面校正'))
  await screen.findByText(/預估室內 66.12/)
  await user.click(screen.getByText('採用建議比例'))
  await user.click(screen.getByText('立即儲存'))
  await screen.findByText('已儲存')
  expect(save.mock.calls.at(-1)?.[0].source?.scaleMethod).toBe('user_area')
})

it('blocks 3D generation until the sample area suggestion is accepted and saved', async () => {
  const p = connect()
  p.extraction!.scaleSuggestion = {
    label: '室內坪數 20坪',
    areaM2: 66.1157,
    mmPerPx: 10,
    impliedInteriorM2: 66.1157,
  }
  const user = userEvent.setup()
  render(<Homebody />)
  await user.click(await screen.findByText('體驗範例'))
  const sampleButton = await screen.findByText('使用範例平面圖 · 0 點')
  await waitFor(() => expect(sampleButton.hasAttribute('disabled')).toBe(false))
  await user.click(sampleButton)
  await screen.findByText('已儲存')
  await user.click(screen.getByText('3D 空間'))
  expect((await screen.findByRole('button', { name: /AI 高品質/ })).hasAttribute('disabled')).toBe(true)
  await user.click(screen.getByText('回到平面校正'))
  await user.click(await screen.findByText('採用建議比例'))
  await user.click(screen.getByText('立即儲存'))
  await screen.findByText('已儲存')
  const id = location.pathname.split('/')[2]
  const saved = await api.project(id)
  expect(saved.plan.source?.scaleMethod).toBe('user_area')
  expect(saved.issues).toEqual([])
  await user.click(screen.getByText('立面圖'))
  await screen.findByText('列印 / PDF')
  await api.remove(id)
})

it('previews without saving, applies a layout and undoes replacement as one edit', async () => {
  connect()
  // jsdom has no modal top layer.
  HTMLDialogElement.prototype.showModal = function () { this.open = true }
  HTMLDialogElement.prototype.close = function () { this.open = false }
  const user = userEvent.setup()
  const { container } = render(<Homebody />)
  await user.click(await screen.findByText('體驗範例'))
  const sample = await screen.findByText('使用範例平面圖 · 0 點')
  await waitFor(() => expect(sample.hasAttribute('disabled')).toBe(false))
  await user.click(sample)
  await screen.findByText('已儲存')
  const launch = screen.getByRole('button', { name: 'AI 自動配置' })
  expect(launch.hasAttribute('disabled')).toBe(true)
  await user.type(screen.getByLabelText('室內坪數'), '20')
  await user.click(screen.getByText('確認輸入坪數'))
  await user.click(screen.getByText('立即儲存'))
  await screen.findByText('已儲存')
  const layout = vi.spyOn(api, 'autolayout')
  const furniture = () =>
    Array.from(container.querySelectorAll('.plan [data-kind=item]'), (node) => node.getAttribute('data-id'))
  await user.click(launch)
  await user.selectOptions(screen.getByLabelText('方案數'), '2')
  await user.click(screen.getByLabelText('在家工作書桌'))
  layout.mockRejectedValueOnce(new ApiError('x', 402, 'INSUFFICIENT_CREDITS'))
  await user.click(screen.getByText('產生方案 · 0 點'))
  expect((await screen.findByRole('alert')).textContent).toContain('點數不足')
  await user.click(screen.getByText('產生方案 · 0 點'))
  expect(layout.mock.calls[1][1]).toMatchObject({
    variants: 2,
    needs: { wfhDesk: true },
    replaceExisting: false,
  })
  expect(await screen.findAllByRole('img', { name: /平面預覽/ })).toHaveLength(2)
  expect(screen.getAllByRole('listitem').length).toBeGreaterThan(0)
  expect(furniture()).toEqual([])
  await user.click(screen.getByText('套用標準配置'))
  const original = furniture()
  expect(original.length).toBeGreaterThan(1)
  await user.click(screen.getByText('立即儲存'))
  await screen.findByText('已儲存')
  await user.click(launch)
  await user.click(screen.getByLabelText('取代已有家具的房間'))
  await user.click(screen.getByText('產生方案 · 0 點'))
  await user.click(await screen.findByText('套用收納加強'))
  expect(furniture().length).toBeGreaterThan(0)
  expect(furniture()).not.toEqual(original)
  await user.click(screen.getByTitle(/^復原 /))
  expect(furniture()).toEqual(original)
  await user.click(screen.getByTitle(/^復原 /))
  expect(furniture()).toEqual([])
})

it('validates import areas and sends only the selected mode on extraction and retry', async () => {
  const plan = structuredClone(connect())
  plan.extraction!.warnings = [{ code: 'AREA_SCALE_APPLIED', message: '已依權狀換算比例尺' }]
  const extract = vi.spyOn(api, 'extract').mockRejectedValueOnce(new Error('retry')).mockResolvedValue({
    plan, issues: [], replayed: true, cached: false, warnings: [], needsCalibration: false,
  })
  const user = userEvent.setup()
  const { container } = render(<Homebody />)
  await user.click(await screen.findByRole('button', { name: '體驗範例' }))
  const submit = await screen.findByRole('button', { name: /使用範例平面圖/ })
  expect((screen.getByLabelText('自動推估') as HTMLInputElement).checked).toBe(true)
  await user.click(screen.getByLabelText('室內坪數'))
  const change = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })
  change('室內坪數（坪）', '0')
  screen.getByText('坪數需大於 0')
  expect(submit.hasAttribute('disabled')).toBe(true)
  change('室內坪數（坪）', '501')
  screen.getByText('室內坪數需在 500 坪以內')
  const file = container.querySelector('input[type=file]')!
  fireEvent.change(file, { target: { files: [new File([], 'scan.glb')] } })
  expect(screen.queryByText('比例尺換算（選填）')).toBeNull()
  fireEvent.change(file, { target: { files: [] } })
  change('室內坪數（坪）', '22.5')
  screen.getByText('約 74.4 m²')
  await user.click(submit)
  const retry = await screen.findByRole('button', { name: /重新辨識/ })
  expect(extract.mock.calls[0][1]).toEqual({ indoorPing: 22.5 })
  await user.click(screen.getByLabelText('權狀＋公設比'))
  screen.getByText('請輸入權狀坪數與公設比')
  change('權狀坪數（坪）', '34')
  change('公設比（%）', '80')
  screen.getByText('公設比需介於 0–79%')
  change('公設比（%）', '33')
  screen.getByText('換算室內約 22.8 坪（75.3 m²）')
  await user.click(retry)
  expect(extract.mock.calls[1][1]).toEqual({ titlePing: 34, publicRatioPct: 33 })
  await screen.findByText(/已依權狀換算比例尺/)
})
