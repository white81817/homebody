import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type Page } from '@playwright/test'

const here = path.dirname(fileURLToPath(import.meta.url))
const shots = path.resolve(here, '../../docs/screenshots')
const fixtures = path.resolve(here, '../../backend/fixtures')

function watchErrors(page: Page) {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  return errors
}
const shot = (page: Page, name: string) =>
  page.screenshot({
    path: path.join(shots, name + '.png'),
    animations: 'disabled',
  })
const click = (page: Page, name: string) => page.getByText(name, { exact: true }).click()
const nav = (page: Page, name: string) => page.locator('header nav').getByText(name, { exact: true }).click()
const saved = (page: Page) => expect(page.locator('.save')).toHaveText('已儲存', { timeout: 15_000 })

/** Server copy of the project, read with the edit token the app stored in localStorage. */
async function serverPlan(page: Page) {
  const id = page.url().split('/p/')[1].split('/')[0]
  return page.evaluate(async (id) => {
    const token = localStorage.getItem('homebody.token.' + id)!
    const r = await fetch('/api/projects/' + id, {
      headers: { 'X-Edit-Token': token },
    })
    return (await r.json()).plan
  }, id)
}
/** Number of furniture groups in the live three.js scene. */
const sceneItems = (page: Page) =>
  page.locator('.viewer canvas').evaluate((c) => {
    const scene = (c as unknown as { __homebodyScene?: import('three').Scene }).__homebodyScene
    let n = 0
    scene?.traverse((o) => {
      if (o.userData.itemId) n++
    })
    return n
  })
/** Decoded SVG markup of the elevation currently on the paper. */
const currentSvg = (page: Page) =>
  page
    .locator('.paper img.current')
    .getAttribute('src')
    .then((src) => decodeURIComponent(src!.replace(/^data:image\/svg\+xml;charset=utf-8,/, '')))
async function waitForCanvas(page: Page) {
  await expect(page.locator('.viewer canvas')).toBeVisible()
  // Give swiftshader a few frames (shadow maps, furniture meshes).
  await page.waitForFunction(() => {
    const c = document.querySelector('.viewer canvas') as HTMLCanvasElement | null
    return !!c && c.width > 0 && '__homebodyScene' in c
  })
  await page.waitForTimeout(1500)
}

async function enterArea(page: Page, ping: string) {
  await page.getByLabel('室內坪數').fill(ping)
  await click(page, '確認輸入坪數')
  await expect(page.getByText('比例已確認')).toBeVisible()
  await saved(page)
}

test('範例平面圖 → 2D 校正 → 3D → 立面圖 → 家具', async ({ page }) => {
  const errors = watchErrors(page)

  // Landing
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1 })).toContainText('從一張平面圖')
  await expect(page.locator('.provider')).toHaveText('範例辨識模式')
  await shot(page, 'landing')

  // Create the demo project → upload screen
  await page.getByRole('button', { name: '體驗範例' }).click()
  await expect(page).toHaveURL(/\/p\/[^/]+\/upload\?sample=1$/)
  await expect(page.getByRole('heading', { name: '匯入空間資料' })).toBeVisible()
  await shot(page, 'upload')

  // Extraction with the mock provider
  await page.getByRole('button', { name: '使用範例平面圖 · 0 點' }).click()
  await expect(page).toHaveURL(/\/edit$/)
  await expect(page.locator('.plan image')).toHaveAttribute('href', /^blob:/)
  await saved(page)
  const walls = page.locator('.plan [data-kind=wall]')
  expect(await walls.count()).toBeGreaterThan(8)
  const rooms = page.locator('.plan polygon[data-id]')
  expect(await rooms.count()).toBeGreaterThanOrEqual(4)
  for (const name of ['主臥室', '客廳'])
    await expect(page.locator('.plan text', { hasText: name })).toBeVisible()
  await expect(page.locator('footer')).toContainText(/\d+ 個空間 · \d+ 面牆 · \d+ 個門窗/)
  const extracted = await serverPlan(page)
  expect(extracted.rooms.length).toBe(await rooms.count())
  await shot(page, 'editor-2d')

  await nav(page, '3D 空間')
  await expect(page.getByRole('button', { name: /AI 高品質/ })).toBeDisabled()
  await expect(page.locator('canvas')).toHaveCount(0)
  await nav(page, '立面圖')
  await expect(page.getByText(/比例尺尚未確認/)).toBeVisible()
  await expect(page.locator('.paper')).toHaveCount(0)
  await click(page, '回到平面校正')
  await expect(page.getByText(/預估室內/)).toBeVisible()
  const layout = page.getByRole('button', { name: 'AI 自動配置' })
  await expect(layout).toBeDisabled()
  await click(page, '採用建議比例')
  await saved(page)
  expect((await serverPlan(page)).source.scaleMethod).toBe('user_area')

  // A layout stays a draft until selected. One undo removes all new items.
  await layout.click()
  await click(page, '產生方案 · 0 點')
  await expect(page.getByRole('img', { name: /平面預覽/ })).toHaveCount(3)
  const layoutItems = page.locator('.plan [data-kind=item]')
  await expect(layoutItems).toHaveCount(0)
  await click(page, '套用標準配置')
  await expect(layoutItems.first()).toBeVisible()
  await saved(page)
  const count = await layoutItems.count()
  expect((await serverPlan(page)).furniture).toHaveLength(count)
  await nav(page, '3D 空間')
  await waitForCanvas(page)
  await expect.poll(() => sceneItems(page)).toBe(count)
  await nav(page, '平面校正')
  await page.getByTitle(/^復原 /).click()
  await expect(layoutItems).toHaveCount(0)
  await saved(page)
  expect((await serverPlan(page)).furniture ?? []).toHaveLength(0)

  // Rename a room; autosave persists it
  await page.locator('aside .room').filter({ hasText: '主臥室' }).click()
  const name = page.getByLabel('名稱')
  await name.fill('我的臥室')
  await name.press('Enter')
  await expect(page.locator('.plan text', { hasText: '我的臥室' })).toBeVisible()
  await saved(page)
  await expect
    .poll(async () => (await serverPlan(page)).rooms.map((r: { name: string }) => r.name))
    .toContain('我的臥室')
  const room = (await serverPlan(page)).rooms.find((r: { name: string }) => r.name === '我的臥室')

  // 3D orbit and walk
  await nav(page, '3D 空間')
  await waitForCanvas(page)
  await expect(page.getByRole('button', { name: '環視' })).toHaveClass(/active/)
  await shot(page, 'view-3d-orbit')
  const cameraZ = () =>
    page.locator('.viewer canvas').evaluate(
      (el) =>
        (
          el as HTMLCanvasElement & {
            __homebodyCamera: { position: { z: number } }
          }
        ).__homebodyCamera.position.z,
    )
  const before = await cameraZ()
  await page.keyboard.down('ArrowUp')
  try {
    await expect.poll(cameraZ).toBeLessThan(before - 0.1)
  } finally {
    await page.keyboard.up('ArrowUp')
  }
  await page.getByRole('button', { name: '漫遊' }).click()
  await expect(page.getByRole('button', { name: '漫遊' })).toHaveClass(/active/)
  await expect(page.locator('.viewer .hint')).toContainText('Esc 結束漫遊')
  await page.keyboard.down('w')
  await page.waitForTimeout(400)
  await page.keyboard.up('w')
  await page.waitForTimeout(500)
  await shot(page, 'view-3d-walk')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('button', { name: '環視' })).toHaveClass(/active/)

  // Elevations: SVG with dimension text, SVG + DXF downloads
  await nav(page, '立面圖')
  const select = page.getByLabel('選擇空間')
  await select.selectOption(room.id)
  await expect(page.locator('.paper img.current')).toHaveAttribute('alt', '我的臥室 立面 A')
  const width = Number(
    (await page.locator('aside p', { hasText: '淨寬' }).textContent())!.match(/淨寬 (\d+)/)![1],
  )
  expect(width).toBeGreaterThan(1000)
  const svg = await currentSvg(page)
  expect(svg).toMatch(/^<svg|^<\?xml/)
  const texts = [...svg.matchAll(/<text[^>]*>([^<]*)<\/text>/g)].map((m) => m[1])
  expect(texts).toContain(String(width))
  expect(texts.filter((t) => /^\d{3,5}$/.test(t)).length).toBeGreaterThan(2)
  await shot(page, 'elevations')
  const [svgFile] = await Promise.all([page.waitForEvent('download'), click(page, '下載本張 SVG')])
  expect(await svgFile.failure()).toBeNull()
  expect(svgFile.suggestedFilename()).toMatch(/\.svg$/)
  expect(readFileSync((await svgFile.path())!, 'utf8')).toContain(String(width))
  const [dxfFile] = await Promise.all([page.waitForEvent('download'), click(page, 'DXF')])
  expect(await dxfFile.failure()).toBeNull()
  expect(dxfFile.suggestedFilename()).toMatch(/\.dxf$/)
  const dxf = readFileSync((await dxfFile.path())!, 'utf8')
  expect(dxf).toMatch(/SECTION[\s\S]*ENTITIES[\s\S]*EOF\s*$/)

  // Catalog: filter by room, place an item in the selected room
  await nav(page, '平面校正')
  await page.locator('.plan text', { hasText: '我的臥室' }).click()
  await expect(page.getByLabel('名稱')).toHaveValue('我的臥室')
  await click(page, '家具')
  const items = page.locator('aside.catalog article, aside .catalog article')
  await expect(items.first()).toBeVisible()
  await expect(items).toHaveCount(115)
  await expect(page.locator('.catalog h4')).toHaveText([
    '客廳',
    '餐廳',
    '臥室',
    '書房',
    '廚房與家電',
    '衛浴',
    '玄關與收納',
  ])
  await expect(page.locator('.catalog')).not.toContainText(/IKEA|前往商店|NT\$/)
  const group = page.getByLabel('家具空間')
  await group.selectOption('衛浴')
  await expect(items).toHaveCount(12)
  await expect(page.locator('.catalog [data-symbol=toilet]')).toBeVisible()
  await group.selectOption('臥室')
  await expect(items).toHaveCount(20)
  await shot(page, 'catalog')
  const pick = { id: 'bed-double', nameZh: '軟包低床架標準雙人床' }
  await page
    .getByTitle('放入 ' + pick.nameZh, { exact: true })
    .first()
    .click()
  await expect(page.locator('.plan [data-kind=item]')).toHaveCount(1)
  await expect(page.locator('.plan g', { has: page.locator('[data-kind=item]') }).locator('text')).toHaveText(
    pick.nameZh,
  )
  await saved(page)
  const placed = (await serverPlan(page)).furniture
  expect(placed).toHaveLength(1)
  expect(placed[0].catalogId).toBe(pick.id)
  expect(placed[0].size).toMatchObject({ w: 1580, d: 2000 })
  await expect(page.locator('.plan [data-symbol=bed]')).toBeVisible()

  await page.getByTitle('鼠尾草綠').click()
  await expect(page.locator('.plan [data-kind=item]')).toHaveAttribute('fill', /7E9382/)
  await page.keyboard.press('ControlOrMeta+z')
  await expect(page.locator('.plan [data-kind=item]')).toHaveAttribute('fill', '#f4d7ad')
  await page.getByTitle('鼠尾草綠').click()

  // …in 3D
  await nav(page, '3D 空間')
  await waitForCanvas(page)
  expect(await sceneItems(page)).toBe(1)
  await expect(page.locator('.itemtools')).toContainText(pick.nameZh)
  await expect(page.getByTitle('鼠尾草綠')).toHaveAttribute('aria-pressed', 'true')
  await click(page, '皮革')
  await saved(page)
  expect((await serverPlan(page)).furniture[0]).toMatchObject({ color: '#7E9382', material: 'leather' })
  await page.getByLabel('矮牆').check()
  await page.waitForTimeout(800)
  await shot(page, 'furniture-placed-3d')
  await page.getByLabel('矮牆').uncheck()

  // …and in an elevation of that room (the instance snaps against a wall)
  await nav(page, '立面圖')
  await select.selectOption(room.id)
  let found = ''
  for (const letter of ['A', 'B', 'C', 'D']) {
    const face = page.locator('aside .row button', {
      hasText: new RegExp('^' + letter + '$'),
    })
    if (!(await face.count())) continue
    await face.click()
    if ((await currentSvg(page)).includes(pick.nameZh)) {
      found = letter
      break
    }
  }
  expect(found, 'furniture label on one of the room elevations').not.toBe('')
  await shot(page, 'furniture-elevation')
  const pdf = await page.pdf({ format: 'A3', landscape: true, preferCSSPageSize: true })
  expect(pdf.subarray(0, 5).toString()).toBe('%PDF-')

  // Everything survives a reload
  await page.reload()
  await nav(page, '平面校正')
  await expect(page.locator('aside')).toContainText('我的臥室')
  await expect(page.locator('.plan [data-kind=item]')).toHaveAttribute('fill', /7E9382/)
  await expect(page.locator('.plan [data-kind=item]')).toHaveCount(1)
  expect(errors).toEqual([])
})

test('RoomPlan JSON 掃描匯入', async ({ page }) => {
  const errors = watchErrors(page)
  await page.goto('/new')
  await page.getByLabel('專案名稱').fill('RoomPlan 掃描')
  await page.getByRole('button', { name: '建立專案' }).click()
  await page.locator('input[type=file]').setInputFiles(path.join(fixtures, 'roomplan_2r.json'))
  await expect(page.locator('.drop')).toContainText('roomplan_2r.json')
  await page.getByRole('button', { name: '匯入檔案' }).click()
  await expect(page).toHaveURL(/\/edit$/)
  await expect(page.locator('footer')).toContainText('掃描匯入')
  await expect(page.locator('.plan image')).toHaveCount(0)
  expect(await page.locator('.plan [data-kind=wall]').count()).toBeGreaterThanOrEqual(4)
  expect(await page.locator('.plan polygon[data-id]').count()).toBeGreaterThanOrEqual(2)
  const plan = await serverPlan(page)
  expect(plan.scan).toBeTruthy()
  expect(plan.rooms.length).toBeGreaterThanOrEqual(2)
  await shot(page, 'scan-import')
  await enterArea(page, '10')
  await nav(page, '立面圖')
  await expect(page.locator('.paper img.current')).toBeVisible()
  await nav(page, '3D 空間')
  await waitForCanvas(page)
  expect(errors).toEqual([])
})

test('GLB 概略掃描匯入', async ({ page }) => {
  await page.goto('/new')
  await page.getByLabel('專案名稱').fill('GLB 掃描')
  await page.getByRole('button', { name: '建立專案' }).click()
  await page.locator('input[type=file]').setInputFiles(path.join(fixtures, 'box.glb'))
  await page.getByRole('button', { name: '匯入檔案' }).click()
  await expect(page.locator('footer')).toContainText('概略掃描')
  await enterArea(page, '3.6')
  await nav(page, '立面圖')
  await expect(page.locator('.paper img.current')).toBeVisible()
})

test('footer stays at the bottom when 3D is blocked by plan issues', async ({ page }) => {
  // A mesh slice of a furnished Blender export (doors open, both wall faces) leaves a sliver
  // room, so the 3D tab shows the 請先完成校正 card instead of the canvas.
  await page.goto('/new')
  await page.getByLabel('專案名稱').fill('Blocked')
  await page.getByRole('button', { name: '建立專案' }).click()
  await page
    .locator('input[type=file]')
    .setInputFiles(path.join(here, '../../docs/astra-test/astra_model.glb'))
  await page.getByRole('button', { name: '匯入檔案' }).click()
  await expect(page.locator('footer')).toContainText('概略掃描')
  await nav(page, '3D 空間')
  await expect(page.getByRole('heading', { name: '請先完成校正' })).toBeVisible()
  const box = (await page.locator('footer').boundingBox())!
  expect(box.y + box.height).toBeCloseTo(page.viewportSize()!.height, 0)
})

test('照片重建 → 草稿儲存、AI 模型、可編輯幾何、立面與刪除', async ({ page }) => {
  const errors = watchErrors(page)
  await page.goto('/')
  await page.getByRole('link', { name: /用照片.*建立 3D/ }).click()
  await page.getByLabel('專案名稱').fill('租屋處・臥室')
  await click(page, '建立專案')
  const picker = page.locator('input[type=file]')
  await picker.setInputFiles(
    [1, 3].map((i) => path.join(here, '../../docs/astra-test/photo/photo_' + i + '.jpg')),
  )
  await page.getByLabel(/已知尺寸/).fill('房門高度約 2100 mm')
  await expect(page.locator('.photos img')).toHaveCount(2)
  await expect(page.getByRole('button', { name: '開始重建 · 0 點' })).toBeEnabled()
  await shot(page, 'recon-upload')
  await click(page, '開始重建 · 0 點')
  await expect(page.getByRole('status')).toContainText(/排入佇列|正在建立/)
  await expect(page).toHaveURL(/\/edit$/)
  await saved(page)
  expect((await serverPlan(page)).reconstruction).toMatchObject({
    input: 'photos',
    frameCount: 2,
    provider: 'mock',
  })
  await expect(page.locator('.plan [data-kind=wall]')).toHaveCount(4)
  await enterArea(page, '6')
  await nav(page, '3D 空間')
  await expect(page.locator('.asset-viewer canvas')).toBeVisible()
  await expect(page.locator('.model-panel')).toContainText('DEMO_RESULT')
  await expect(page.locator('.model-panel')).toContainText('150 mm')
  await page.waitForTimeout(1000)
  await shot(page, 'recon-result-3d')
  await click(page, '可編輯幾何')
  await waitForCanvas(page)
  await expect(page.getByRole('button', { name: '漫遊' })).toBeEnabled()
  await click(page, 'AI 3D 模型')
  await expect(page.locator('.asset-viewer canvas')).toBeVisible()
  await nav(page, '立面圖')
  await expect(page.locator('.paper img.current')).toBeVisible()
  await nav(page, '平面校正')
  await click(page, '家具')
  await page.locator('aside article button').first().click()
  await expect(page.locator('.plan [data-kind=item]')).toHaveCount(1)
  await saved(page)
  await page.locator('header .brand').click()
  page.once('dialog', (dialog) => dialog.accept())
  await page.getByRole('button', { name: /刪除專案/ }).click()
  await expect(page.locator('.projects')).not.toContainText('租屋處・臥室')
  expect(errors).toEqual([])
})

test('高品質 3D 模型 → 改變牆高後重新比對', async ({ page }) => {
  const errors = watchErrors(page)
  await page.goto('/')
  await click(page, '體驗範例')
  await click(page, '使用範例平面圖 · 0 點')
  await saved(page)
  await click(page, '採用建議比例')
  await saved(page)
  await nav(page, '3D 空間')
  await click(page, 'AI 高品質 3D 模型 · 0 點')
  await expect(page.getByRole('status')).toContainText(/排入佇列|正在建立/)
  await expect(page.getByText('尺寸皆在容許誤差內')).toBeVisible()
  await expect(page.locator('.model-panel')).toContainText('未產生 GLB')
  await nav(page, '平面校正')
  const point = await page
    .locator('.plan line[data-kind=wall]')
    .first()
    .evaluate((el) => {
      const line = el as SVGLineElement
      const p = line.getPointAtLength(line.getTotalLength() * 0.1).matrixTransform(line.getScreenCTM()!)
      return { x: p.x, y: p.y }
    })
  await page.mouse.click(point.x, point.y)
  await page.getByLabel('牆高').fill('3700')
  await page.getByLabel('牆高').press('Enter')
  await saved(page)
  await nav(page, '3D 空間')
  await page.getByRole('button', { name: /重新比對/ }).click()
  await expect(page.locator('.difference')).toContainText('3700 mm')
  await waitForCanvas(page)
  await shot(page, 'model3d-crosscheck')
  expect((await serverPlan(page)).walls[0].height).toBe(3700)
  expect(errors).toEqual([])
})

test('方案與點數顯示公開價格，試行期間無法付款', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('link', { name: '方案與點數' }).click()
  await expect(page).toHaveURL(/\/pricing$/)
  await expect(page.getByRole('heading', { name: '設計師 Pro' })).toBeVisible()
  await expect(page.locator('.rates')).toContainText('影片重建')
  await expect(page.getByRole('button', { name: '前往結帳' })).toHaveCount(6)
  await expect(page.getByRole('button', { name: '前往結帳' }).first()).toBeDisabled()
  await shot(page, 'pricing')
})

test('拖放與調整衛浴設備，漫遊保留模型', async ({ page }) => {
  const errors = watchErrors(page)
  await page.goto('/')
  await click(page, '體驗範例')
  await click(page, '使用範例平面圖 · 0 點')
  await saved(page)
  await click(page, '採用建議比例')
  await saved(page)
  await click(page, '家具')
  await page.getByLabel('家具空間').selectOption('衛浴')
  await page
    .locator('.catalog article')
    .filter({ hasText: '免治馬桶' })
    .dragTo(page.locator('.plan text').filter({ hasText: '衛浴' }).first())
  await expect(page.locator('.plan [data-symbol=toilet]')).toBeVisible()
  await page.getByTitle('順時針旋轉 (R)', { exact: true }).click()
  const width = page.getByLabel('寬度', { exact: true })
  await width.fill('430')
  await width.press('Enter')
  await expect(page.locator('.plan [data-kind=item]')).toHaveAttribute('width', '430')
  await saved(page)
  expect((await serverPlan(page)).furniture[0]).toMatchObject({
    catalogId: 'toilet',
    rotation: 15,
    size: { w: 430, d: 700 },
  })
  await nav(page, '3D 空間')
  await waitForCanvas(page)
  await page.getByRole('button', { name: '漫遊' }).click()
  await expect.poll(() => sceneItems(page)).toBe(1)
  expect(errors).toEqual([])
})
