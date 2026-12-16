import { defineConfig } from '@playwright/test'

const production = process.env.E2E_PROD === '1'
const api = 'http://127.0.0.1:18123'
const dev = 'http://127.0.0.1:15173'
export default defineConfig({
  testDir: 'e2e',
  outputDir: 'node_modules/.cache/homebody/tests',
  workers: 1,
  timeout: 45000,
  use: {
    baseURL: production ? api : dev,
    viewport: { width: 1360, height: 880 },
    launchOptions: { args: ['--enable-unsafe-swiftshader'] },
  },
  webServer: [
    {
      command: `cd ../backend && env -i .venv/bin/python -c 'from app.main import create_app, Settings; import uvicorn; uvicorn.run(create_app(Settings(_env_file=None,vision_provider="mock",data_dir="../frontend/node_modules/.cache/homebody/db-${process.pid}")),port=18123)'`,
      url: api + '/api/health',
    },
    ...(production
      ? []
      : [
          {
            command: 'npm run dev -- --host 127.0.0.1 --port 15173 --strictPort',
            env: { HOMEBODY_BACKEND: api },
            url: dev,
          },
        ]),
  ],
})
