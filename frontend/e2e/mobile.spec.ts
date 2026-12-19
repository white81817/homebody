import { test, expect } from "@playwright/test";
test.use({
  viewport: { width: 390, height: 844 },
  hasTouch: true,
  isMobile: true,
});
test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await page.getByText("體驗範例", { exact: true }).tap();
  await page.getByText("使用範例平面圖 · 0 點", { exact: true }).tap();
  await expect(page.locator(".save")).toHaveText("已儲存");
  await page.locator(".sheet-handle").tap();
  await page.getByText("採用建議比例", { exact: true }).tap();
  await expect(page.locator(".save")).toHaveText("已儲存");
});
test("行動版面板與家具換款", async ({ page }) => {
  const sheet = page.locator(".mobile-sheet");
  const handle = page.locator(".sheet-handle");
  const fits = async () =>
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - innerWidth,
      ),
    ).toBeLessThanOrEqual(2);
  await fits();
  await expect(sheet).toHaveAttribute("data-stop", "half");
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: [{ x: 190, y: 430 }],
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchMove",
    touchPoints: [{ x: 190, y: 210 }],
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchEnd",
    touchPoints: [],
  });
  await expect(sheet).toHaveAttribute("data-stop", "full");
  await expect(sheet).toHaveCSS("height", /692/);
  await handle.tap();
  await expect(sheet).toHaveAttribute("data-stop", "peek");
  await page.screenshot({ path: "/tmp/homebody-mobile/editor.png" });
  await page.locator(".planner-launch").tap();
  await expect(page.locator(".planner")).toHaveCSS("width", "390px");
  await page.getByLabel("關閉規劃師").tap();
  await expect(page.locator(".planner")).toBeHidden();
  await handle.tap();
  const style = page.getByText("裝潢與風格", { exact: true });
  await style.tap();
  await expect(page.locator(".style-panel")).toHaveAttribute("open", "");
  await style.tap();
  await handle.tap();
  await page.getByText("家具", { exact: true }).tap();
  await page.getByTitle("放入 雲朵雙人沙發", { exact: true }).tap();
  await handle.tap();
  await page.locator(".plan").tap({ position: { x: 5, y: 5 } });
  await page.locator("[data-kind=item]").first().tap();
  await expect(sheet).toHaveAttribute("data-stop", "half");
  await expect(page.getByText("圖片清單・原地換款")).toBeInViewport();
  await expect(handle).toHaveText("雲朵雙人沙發");
  await fits();
  await page.screenshot({ path: "/tmp/homebody-mobile/swap.png" });
});
test("雙指縮放", async ({ page }) => {
  await page.locator(".sheet-handle").tap();
  const svg = page.locator("svg.plan");
  const width = () =>
    svg.evaluate((el) => (el as SVGSVGElement).viewBox.baseVal.width);
  const before = await width();
  const cdp = await page.context().newCDPSession(page);
  const points = (d: number) =>
    [1, 2].map((id) => ({ id, x: 195 + (id === 1 ? -d : d), y: 420 }));
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchStart",
    touchPoints: points(45),
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchMove",
    touchPoints: points(90),
  });
  await cdp.send("Input.dispatchTouchEvent", {
    type: "touchEnd",
    touchPoints: [],
  });
  await expect.poll(width).toBeCloseTo(before / 2);
});

test("3D 空間底部抽屜與建模面板", async ({ page }) => {
  const fits = async () => {
    const size = await page.evaluate(() => ({
      overflow: document.documentElement.scrollWidth - innerWidth,
      width: innerWidth,
      height: innerHeight,
    }));
    expect(size.overflow).toBeLessThanOrEqual(2);
    expect(size.width).toBe(390);
    expect(size.height).toBe(844);
  };
  await page.locator(".sheet-handle").tap();
  await page.locator("header nav").getByText("3D 空間").tap();
  await expect
    .poll(() =>
      page
        .locator(".viewer canvas")
        .evaluate((c) =>
          Boolean(
            (c as HTMLCanvasElement & { __homebodyScene?: unknown })
              .__homebodyScene,
          ),
        ),
    )
    .toBe(true);
  const sheet = page.locator(".mobile-sheet");
  await fits();
  await expect(sheet).toHaveAttribute("data-stop", "peek");
  await expect(page.locator(".sheet-slot .model-panel")).toHaveCount(1);
  await page.locator(".sheet-handle").tap();
  await expect(sheet).toHaveAttribute("data-stop", "half");
  await page.getByText("裝潢與風格", { exact: true }).tap();
  await expect(page.locator(".style-panel")).toHaveAttribute("open", "");
  await expect(page.locator(".sheet-slot .model-panel")).toBeVisible();
  await fits();
  await page.locator(".sheet-handle").tap();
  await expect(sheet).toHaveAttribute("data-stop", "peek");
  await fits();
});
