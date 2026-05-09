/**
 * render.js – Puppeteer-based headless render runner
 *
 * Usage:
 *   node render.js <floor-plan-json-file> <output-png-file> [width] [height]
 *
 * Example:
 *   node render.js plan.json output.png 2048 1536
 */

import puppeteer from 'puppeteer'
import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'

const __filename = fileURLToPath(import.meta.url)
const __dirname = path.dirname(__filename)

// ── CLI args ──────────────────────────────────────────────────────────────────

const [, , jsonFile, outputFile, widthArg = '2048', heightArg = '1536'] = process.argv

if (!jsonFile || !outputFile) {
  console.error('Usage: node render.js <floor-plan-json-file> <output-png-file> [width] [height]')
  process.exit(1)
}

const width = parseInt(widthArg, 10)
const height = parseInt(heightArg, 10)

if (isNaN(width) || isNaN(height) || width <= 0 || height <= 0) {
  console.error('Width and height must be positive integers.')
  process.exit(1)
}

// ── Load floor plan ───────────────────────────────────────────────────────────

let floorPlan
try {
  const raw = fs.readFileSync(jsonFile, 'utf-8')
  floorPlan = JSON.parse(raw)
} catch (err) {
  console.error(`Failed to read floor plan from "${jsonFile}":`, err.message)
  process.exit(1)
}

// ── Renderer path ─────────────────────────────────────────────────────────────

const rendererDir = path.resolve(__dirname, '../renderer')
const rendererHtml = path.join(rendererDir, 'index.html')

if (!fs.existsSync(rendererHtml)) {
  console.error(
    `Renderer HTML not found at "${rendererHtml}". ` +
    'Run "npm run build" in the renderer directory first.',
  )
  process.exit(1)
}

// ── Launch Puppeteer ──────────────────────────────────────────────────────────

console.log(`Launching browser (${width}×${height})...`)

const browser = await puppeteer.launch({
  headless: 'new',
  args: [
    '--no-sandbox',
    '--disable-setuid-sandbox',
    '--enable-webgl',
    '--use-gl=swiftshader',
    '--disable-web-security',        // allow file:// cross-origin imports
    '--allow-file-access-from-files',
    `--window-size=${width},${height}`,
  ],
})

const page = await browser.newPage()

// Capture console output from the renderer
page.on('console', (msg) => {
  const type = msg.type()
  if (type === 'error') {
    console.error('[renderer]', msg.text())
  } else if (type === 'warn') {
    console.warn('[renderer]', msg.text())
  } else {
    console.log('[renderer]', msg.text())
  }
})

page.on('pageerror', (err) => {
  console.error('[renderer page error]', err.message)
})

await page.setViewport({ width, height })

// ── Load renderer HTML ────────────────────────────────────────────────────────

console.log('Loading renderer...')
await page.goto(`file://${rendererHtml}`, { waitUntil: 'domcontentloaded' })

// ── Inject floor plan data before scene.ts loads ──────────────────────────────

await page.evaluate(
  (plan, w, h) => {
    window.__FLOOR_PLAN__ = plan
    window.__RENDER_SETTINGS__ = { width: w, height: h, quality: 'high' }
  },
  floorPlan,
  width,
  height,
)

// ── Wait for render complete event (timeout 30 s) ─────────────────────────────

console.log('Rendering scene...')

let dataUrl
try {
  dataUrl = await page.evaluate(
    () =>
      new Promise((resolve, reject) => {
        const timeout = setTimeout(
          () => reject(new Error('Render timeout after 30 seconds')),
          30_000,
        )

        window.addEventListener('RENDER_COMPLETE', (e) => {
          clearTimeout(timeout)
          resolve(e.detail.dataUrl)
        })

        window.addEventListener('RENDER_ERROR', (e) => {
          clearTimeout(timeout)
          reject(new Error(e.detail.error))
        })
      }),
  )
} catch (err) {
  console.error('Render failed:', err.message)
  await browser.close()
  process.exit(1)
}

// ── Save output PNG ───────────────────────────────────────────────────────────

const base64Data = dataUrl.replace(/^data:image\/png;base64,/, '')
const outputBuffer = Buffer.from(base64Data, 'base64')

try {
  fs.writeFileSync(outputFile, outputBuffer)
  console.log(`Rendered successfully → ${outputFile} (${outputBuffer.length} bytes)`)
} catch (err) {
  console.error(`Failed to write output file "${outputFile}":`, err.message)
  await browser.close()
  process.exit(1)
}

await browser.close()
