// @vitest-environment jsdom
import { beforeEach, afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Routes, Route } from 'react-router-dom'
import Pricing, { Balance, WalletProvider, hostedCheckout, OrderStatus } from './Billing'
import Capture from './Capture'
import { api } from './lib/api'
import type { CheckoutResponse, PricingResponse, ReconstructionConfig } from './lib/plan/types.gen'

beforeEach(() => {
  const store = new Map<string, string>()
  vi.stubGlobal('localStorage', {
    getItem: (k: string) => store.get(k),
    setItem: (k: string, v: string) => store.set(k, v),
  })
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})
const pricing: PricingResponse = {
  billingEnabled: true,
  featureCosts: { photo_to_3d: 123, video_to_3d: 180 },
  paymentProvider: 'mock',
  plans: [
    {
      id: 'free',
      nameZh: '個人方案',
      priceTwdMonthly: 0,
      monthlyCredits: 20,
      features: ['photo_to_3d', 'video_to_3d'],
    },
  ],
  products: [
    {
      id: 'pack',
      nameZh: '200 點',
      credits: 200,
      amountTwd: 188,
      kind: 'credits',
    },
  ],
}
const checkout: CheckoutResponse = {
  actionUrl: 'https://example.invalid/checkout',
  method: 'POST_FORM',
  fields: { Trade: 'mock' },
  provider: 'mock',
  orderId: 'abc',
  amountTwd: 188,
}
function mockWallet() {
  const create = vi.spyOn(api, 'createAccount').mockResolvedValue({
    accountToken: 'wallet',
    id: '1',
    plan: 'free',
    balance: 80,
  })
  vi.spyOn(api, 'account').mockResolvedValue({
    id: '1',
    plan: 'free',
    balance: 80,
    entitlements: pricing.plans[0],
    featureCosts: { photo_to_3d: 50, video_to_3d: 180 },
    recent: [],
  })
  return create
}
it('renders public pricing with billing disabled and does not create an account', async () => {
  const create = mockWallet()
  vi.spyOn(api, 'pricing').mockResolvedValue({
    ...pricing,
    billingEnabled: false,
  })
  render(
    <MemoryRouter>
      <WalletProvider enabled={false}>
        <Pricing />
      </WalletProvider>
    </MemoryRouter>,
  )
  await screen.findByText('個人方案')
  expect(screen.getByText('123 點')).toBeTruthy()
  expect(screen.getByText('NT$188')).toBeTruthy()
  expect((screen.getByRole('button', { name: '前往結帳' }) as HTMLButtonElement).disabled).toBe(true)
  expect(create).not.toHaveBeenCalled()
})
it('uses the hosted POST form with server fields and no local card inputs', async () => {
  mockWallet()
  vi.spyOn(api, 'pricing').mockResolvedValue(pricing)
  const buy = vi.spyOn(api, 'checkout').mockResolvedValue(checkout)
  const submit = vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(function (
    this: HTMLFormElement,
  ) {
    expect(this.action).toBe(checkout.actionUrl)
    expect(this.method).toBe('post')
    expect(new FormData(this).get('Trade')).toBe('mock')
  })
  render(
    <MemoryRouter>
      <WalletProvider enabled>
        <Balance />
        <Pricing />
      </WalletProvider>
    </MemoryRouter>,
  )
  await screen.findByText(/餘額 80 點/)
  fireEvent.click(await screen.findByRole('button', { name: '前往結帳' }))
  await waitFor(() => expect(submit).toHaveBeenCalledOnce())
  expect(buy).toHaveBeenCalledWith('pack', 'wallet')
  expect(document.querySelector('input')).toBeNull()
  expect(() => hostedCheckout({ ...checkout, actionUrl: 'javascript:void(0)' })).toThrow()
})
it('uses plan costs, blocks insufficient video credits and offers photos only without ffmpeg', async () => {
  const create = mockWallet()
  localStorage.setItem('homebody.wallet', 'wallet')
  const config: ReconstructionConfig = {
    enabled: true,
    videoSupported: true,
    maxImages: 12,
    maxVideoSeconds: 60,
    maxUploadBytes: 10e6,
    provider: 'mock',
    model: 'mock',
    blenderEnabled: false,
  }
  const job = { busy: false, start: vi.fn(), result: undefined, status: null }
  const view = (videoSupported: boolean) => (
    <MemoryRouter>
      <WalletProvider enabled>
        <Capture
          id="project1"
          config={{ ...config, videoSupported }}
          job={job}
          key={String(videoSupported)}
        />
      </WalletProvider>
    </MemoryRouter>
  )
  const { container, rerender } = render(view(true))
  await screen.findByText(/開始重建 · 50 點/)
  expect(create).not.toHaveBeenCalled()
  fireEvent.click(screen.getByText('短影片'))
  fireEvent.change(container.querySelector('input[type=file]')!, {
    target: { files: [new File(['clip'], 'room.mov')] },
  })
  expect((screen.getByText(/開始重建 · 180 點/) as HTMLButtonElement).disabled).toBe(true)
  expect(screen.getByText(/點數不足，還差 100 點/)).toBeTruthy()
  rerender(view(false))
  expect(screen.queryByText('短影片')).toBeNull()
  expect(container.querySelector('input[type=file]')?.getAttribute('accept')).not.toContain('mov')
})

const orderId = 'HB0123456789ABCDEF'
function renderReturn(id: string) {
  return render(
    <MemoryRouter initialEntries={['/billing/status/' + id + '?status=paid&next=https://example.org']}>
      <WalletProvider enabled>
        <Routes>
          <Route path="/billing/status/:orderId" element={<OrderStatus />} />
        </Routes>
      </WalletProvider>
    </MemoryRouter>,
  )
}

it('ignores browser claims and waits for authenticated server confirmation', async () => {
  mockWallet()
  localStorage.setItem('homebody.wallet', 'wallet')
  const order = {
    id: orderId,
    productId: 'pack',
    amountTwd: 188,
    provider: 'payuni',
    credits: 200,
    createdAt: '',
  }
  const read = vi
    .spyOn(api, 'order')
    .mockResolvedValueOnce({ ...order, status: 'pending' })
    .mockResolvedValue({ ...order, status: 'paid' })
  renderReturn(orderId)
  await screen.findByText(/等待付款確認/)
  expect(read).toHaveBeenCalledWith(orderId, 'wallet', expect.any(AbortSignal))
  expect(screen.queryByText('付款成功')).toBeNull()
  fireEvent.click(screen.getByText('重新查詢'))
  await screen.findByText('付款成功')
})

it('does not create a replacement wallet on return or use invalid order ids', async () => {
  const create = mockWallet()
  const read = vi.spyOn(api, 'order')
  renderReturn(orderId)
  await screen.findByText(/請使用結帳時/)
  cleanup()
  localStorage.setItem('homebody.wallet', 'wallet')
  renderReturn('invalid')
  await screen.findByText(/缺少有效/)
  expect(create).not.toHaveBeenCalled()
  expect(read).not.toHaveBeenCalled()
})
