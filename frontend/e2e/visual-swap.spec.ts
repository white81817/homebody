import { test, expect } from '@playwright/test'
test('家具原地換款與全室裝潢', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  const click = (text: string) => page.getByText(text, { exact: true }).click()
  const saved = () => expect(page.locator('.save')).toHaveText('已儲存')
  await page.goto('/')
  await click('體驗範例')
  await click('使用範例平面圖 · 0 點')
  await saved()
  await click('採用建議比例')
  await saved()
  await click('家具')
  await expect(page.locator('.catalog .visual-thumb').first()).toBeVisible()
  await page.getByTitle('放入 雲朵雙人沙發', { exact: true }).click()
  const swap = page.locator('.swap button').filter({ hasText: '低背模組三人沙發' })
  await expect(swap.locator('span')).toHaveText(/尺寸剛好|走道偏窄|會碰牆／擋門/)
  await swap.click()
  await expect(page.locator('.itemtools b').first()).toHaveText('低背模組三人沙發')
  const mod = await page.evaluate(() => (/Mac/i.test(navigator.platform) ? 'Meta' : 'Control'))
  const undo = () => page.keyboard.press(mod + '+z')
  await undo()
  await expect(page.locator('.itemtools b').first()).toHaveText('雲朵雙人沙發')
  await click('裝潢與風格')
  const panel = page.locator('.style-panel')
  const pick = (name: string) => panel.getByText(name, { exact: true })
  for (const name of ['北歐簡約', '套用到全室', '木格柵／修飾大樑', '深胡桃木地板', '系統櫃主牆木作']) {
    await pick(name).click()
    if (name !== '套用到全室') await expect(pick(name)).toHaveAttribute('aria-pressed', 'true')
  }
  await undo()
  await expect(pick('鼠尾草綠跳色牆')).toHaveAttribute('aria-pressed', 'true')
  await saved()
  await page.locator('header nav').getByText('3D 空間').click()
  await expect
    .poll(() =>
      page
        .locator('.viewer canvas')
        .evaluate((c) => Boolean((c as HTMLCanvasElement & { __homebodyScene?: unknown }).__homebodyScene)),
    )
    .toBe(true)
  await click('裝潢與風格')
  await expect(pick('深胡桃木地板')).toHaveAttribute('aria-pressed', 'true')
  const ceilings = () =>
    page.locator('.viewer canvas').evaluate((c) => {
      const scene = (c as HTMLCanvasElement & { __homebodyScene: import('three').Scene }).__homebodyScene
      const visible: boolean[] = []
      scene.traverse((o) => {
        if (o.name === 'room-ceiling' && o.children.length) visible.push(o.visible)
      })
      return visible
    })
  await expect
    .poll(async () => {
      const values = await ceilings()
      return values.length > 1 && values.every((v) => !v)
    })
    .toBe(true)
  await click('漫遊')
  await expect.poll(async () => (await ceilings()).some(Boolean)).toBe(true)
  expect(errors).toEqual([])
})
