import { defineConfig } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import path from 'node:path'

// The config is evaluated by the runner and again by every worker. Workers inherit the runner's
// environment, so the port and data directory chosen here stay the same everywhere.
process.env.HOMEBODY_E2E_PORT ??= execFileSync(process.execPath, [
  '-e',
  "const s=require('net').createServer().listen(0,'127.0.0.1',()=>{process.stdout.write(String(s.address().port));s.close()})",
]).toString()
process.env.HOMEBODY_E2E_DATA ??= mkdtempSync(path.join(tmpdir(), 'homebody-e2e-'))

const port = process.env.HOMEBODY_E2E_PORT
const data = process.env.HOMEBODY_E2E_DATA
const python = process.env.HOMEBODY_PYTHON ?? '.venv/bin/python'
const base = `http://127.0.0.1:${port}`
// `.env` is ignored and the environment is cleared, so no provider key can reach the server.
const server = [
  `cd ../backend && env -i PHOTO3D_PROVIDER=mock PYTHONDONTWRITEBYTECODE=1 ${python} -c`,
  JSON.stringify(
    'from app.main import create_app, Settings; import uvicorn; ' +
      `uvicorn.run(create_app(Settings(_env_file=None, vision_provider="mock", data_dir=${JSON.stringify(data)})), ` +
      `host="127.0.0.1", port=${port}, log_level="warning")`,
  ),
].join(' ')

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'node_modules/.cache/homebody/tests',
  globalTeardown: './e2e/teardown.ts',
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL: base,
    viewport: { width: 1440, height: 900 },
    locale: 'zh-TW',
    trace: 'retain-on-failure',
    acceptDownloads: true,
    launchOptions: {
      // Software WebGL so the 3D view renders in headless Chromium and on CI runners without a GPU.
      args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist'],
    },
  },
  webServer: {
    command: (process.env.E2E_SKIP_BUILD === '1' ? '' : 'npm run build && ') + server,
    url: base + '/api/health',
    timeout: 240_000,
    reuseExistingServer: false,
    stdout: 'pipe',
    stderr: 'pipe',
  },
})
