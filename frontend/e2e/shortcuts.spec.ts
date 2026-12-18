import { test, expect } from '@playwright/test'
test('鍵盤快捷鍵', async ({ page }) => {
  const click = (page: import('@playwright/test').Page, text: string) =>
    page.getByText(text, { exact: true }).click()
  const saved = (page: import('@playwright/test').Page) => expect(page.locator('.save')).toHaveText('已儲存')
  await page.goto('/')
  await click(page, '體驗範例')
  await click(page, '使用範例平面圖 · 0 點')
  await saved(page)
  await click(page, '採用建議比例')
  await saved(page)
  await click(page, '家具')
  await page.getByLabel('家具空間').selectOption('衛浴')
  await page.getByLabel('家具空間').blur()
  await page
    .locator('.catalog article')
    .filter({ hasText: '免治馬桶' })
    .dragTo(page.locator('.plan text').filter({ hasText: '衛浴' }).first())
  await expect(page.locator('.plan [data-symbol=toilet]')).toBeVisible()
  const press = (key: string) => page.keyboard.press(key)
  const help = page.getByRole('dialog', { name: '鍵盤快捷鍵' })
  await press('Shift+/')
  await expect(help).toBeVisible()
  await press('Escape')
  await expect(help).toBeHidden()
  await page.getByRole('button', { name: '快捷鍵 ?' }).click()
  await expect(help).toBeVisible()
  await press('Escape')
  const items = page.locator('.plan [data-kind=item]')
  const position = () =>
    items.last().evaluate((el) => el.parentElement!.getAttribute('transform')!.match(/-?\d+/g)!.map(Number))
  const [x, y, r] = await position()
  await press('r')
  await expect.poll(position).toEqual([x, y, (r + 15) % 360])
  const mod = await page.evaluate(() => (/Mac/i.test(navigator.platform) ? 'Meta' : 'Control'))
  await press(mod + '+d')
  await expect(items).toHaveCount(2)
  await press('ArrowRight')
  await expect.poll(position).toEqual([x + 250, y + 200, (r + 15) % 360])
  await press('Delete')
  await expect(items).toHaveCount(1)
  await press(mod + '+z')
  await expect(items).toHaveCount(2)
  const plan = page.locator('svg.plan')
  await press('0')
  const box = (await plan.getAttribute('viewBox'))!
  await press('=')
  await expect(plan).not.toHaveAttribute('viewBox', box)
  await press('0')
  await expect(plan).toHaveAttribute('viewBox', box)
  for (const [key, view] of [
    ['2', '3d'],
    ['3', 'elevations'],
    ['1', 'edit'],
  ]) {
    await press(key)
    await expect(page).toHaveURL(new RegExp('/' + view + '$'))
  }
})
