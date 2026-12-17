// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Homebody } from './App'
import { api } from './lib/api'
import { readFileSync } from 'node:fs'
import type { PlanV1 } from './lib/plan/types.gen'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  history.replaceState(null, '', '/')
})

function setup(provider: string, extractionEnabled: boolean) {
  const store = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => store.get(k) ?? null,
    setItem: (k: string, v: string) => void store.set(k, v),
    removeItem: (k: string) => void store.delete(k),
  })
  const plan: PlanV1 = JSON.parse(readFileSync('../backend/fixtures/sample_2r2l.expected.json', 'utf8'))
  vi.stubGlobal('fetch', async (path: string) => {
    if (path.endsWith('.png')) return new Response('image')
    if (path.endsWith('/jobs')) return Response.json([])
    if (path === '/api/config')
      return Response.json({
        provider,
        reconstruction: { enabled: true, provider, videoSupported: false, maxImages: 12, maxUploadBytes: 1e7 },
        extractionEnabled,
        limits: { maxUploadBytes: 1e6 },
      })
    if (path === '/api/projects') return Response.json({ id: plan.id, editToken: 'demo', version: 1 })
    // A freshly created project has no plan yet, so the upload screen is shown.
    return Response.json({ id: plan.id, plan: { id: plan.id, name: plan.name, meta: plan.meta }, name: plan.name, version: 1, issues: [] })
  })
  URL.createObjectURL = () => 'blob:test'
  URL.revokeObjectURL = () => {}
  vi.spyOn(api, 'upload').mockResolvedValue({} as never)
  const extract = vi.spyOn(api, 'extract').mockResolvedValue({ plan, issues: [], warnings: [] } as never)
  return extract
}

async function uploadPlan(user: ReturnType<typeof userEvent.setup>, container: HTMLElement) {
  await user.click(await screen.findByRole('link', { name: '新增專案' }))
  const name = screen.queryByLabelText('專案名稱')
  if (name) {
    await user.type(name, '真實辨識')
    await user.click(screen.getByRole('button', { name: '建立專案' }))
  }
  await screen.findByText('匯入空間資料')
  const input = container.querySelector<HTMLInputElement>('input[type=file]')!
  await user.upload(input, new File(['png'], 'plan.png', { type: 'image/png' }))
  await user.click(screen.getByRole('button', { name: /^匯入檔案/ }))
}

it.each(['openai', 'anthropic', 'gemini'])(
  'extracts an uploaded floor plan when the provider is %s (not mock)',
  async (provider) => {
    const extract = setup(provider, true)
    const user = userEvent.setup()
    const { container } = render(<Homebody />)
    await uploadPlan(user, container)
    await waitFor(() => expect(extract).toHaveBeenCalled())
    expect(screen.queryByText(/目前僅開放模擬辨識/)).toBeNull()
  },
)

it('still blocks extraction when extraction is disabled', async () => {
  const extract = setup('openai', false)
  const user = userEvent.setup()
  const { container } = render(<Homebody />)
  await uploadPlan(user, container)
  await screen.findByText('目前暫停平面圖辨識，請稍後再試或改用掃描檔。')
  expect(extract).not.toHaveBeenCalled()
})
