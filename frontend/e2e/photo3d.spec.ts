import { expect, test } from '@playwright/test'
import path from 'node:path'

test('照片轉 3D 家具，確認尺寸並放入空間', async ({ page }) => {
  await page.goto('/')
  await page.getByRole('button', { name: '體驗範例' }).click()
  await page.getByRole('button', { name: '使用範例平面圖 · 0 點' }).click()
  await page.getByText('採用建議比例', { exact: true }).click()
  await page.getByText('家具', { exact: true }).click()
  await page.getByText('我的家具', { exact: true }).click()
  await page.getByRole('button', { name: '照片轉 3D 家具' }).click()
  const modal = page.getByRole('dialog')
  await modal.getByLabel('選擇家具照片').setInputFiles(path.resolve('../backend/fixtures/sample_2r2l.png'))
  await modal.getByLabel('名稱').fill('窗邊單椅')
  await modal.getByLabel('寬（毫米）').fill('920')
  await modal.getByRole('button', { name: /生成 3D 模型/ }).click()
  await modal.getByText('直接放入空間').click()
  await expect(page.locator('.save')).toHaveText('已儲存')
  await page.getByText('家具', { exact: true }).click()
  await page.getByText('我的家具', { exact: true }).click()
  await expect(page.locator('.photo-panel article')).toContainText('920 × 820 × 900')

  const loaded = page.waitForResponse((r) => r.url().endsWith('/model.glb') && r.ok())
  await page.locator('header nav').getByText('3D 空間').click()
  await loaded
  await page.waitForFunction(() => {
    const canvas = document.querySelector('.viewer canvas') as
      (HTMLCanvasElement & { __homebodyScene?: import('three').Scene }) | null
    let found = false
    canvas?.__homebodyScene?.traverse((node) => {
      if (
        node.userData.itemId &&
        node.getObjectByProperty('type', 'Group')?.children.some((child) => child.type === 'Group')
      )
        found = true
    })
    return found
  })
})
