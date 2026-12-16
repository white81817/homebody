import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { Coins, ExternalLink } from 'lucide-react'
import { api, ApiError, message } from './lib/api'
import type {
  AccountResponse,
  CheckoutResponse,
  PlanEntitlements,
  PricingResponse,
  Product,
} from './lib/plan/types.gen'

type Wallet = {
  enabled: boolean
  token?: string
  account?: AccountResponse
  error?: string
  refresh: () => void
}
const Billing = createContext<Wallet>({ enabled: false, refresh: () => {} })
export function useWallet() {
  return useContext(Billing)
}

const storageKey = 'homebody.wallet'
export function WalletProvider({ enabled, children }: { enabled: boolean; children: ReactNode }) {
  const [wallet, setWallet] = useState<Omit<Wallet, 'refresh'>>({ enabled })
  const loading = useRef(false)
  const refresh = useCallback(async () => {
    if (!enabled || loading.current) return
    loading.current = true
    try {
      let token = localStorage.getItem(storageKey)
      if (!token) {
        token = (await api.createAccount()).accountToken
        localStorage.setItem(storageKey, token)
      }
      const account = await api.account(token)
      setWallet({ enabled, token, account })
    } catch (e) {
      setWallet({ enabled, error: message(e) })
    } finally {
      loading.current = false
    }
  }, [enabled])
  useEffect(() => {
    void refresh()
    window.addEventListener('focus', refresh)
    window.addEventListener('pageshow', refresh)
    return () => {
      window.removeEventListener('focus', refresh)
      window.removeEventListener('pageshow', refresh)
    }
  }, [refresh])
  return <Billing.Provider value={{ ...wallet, refresh }}>{children}</Billing.Provider>
}

export function Balance() {
  const { enabled, account, error, refresh } = useWallet()
  return (
    <div className="row balance">
      {error && (
        <button title={error} onClick={refresh}>
          重試讀取點數
        </button>
      )}
      <Link to="/pricing">
        <Coins />
        {enabled &&
          (account
            ? '餘額 ' + account.balance.toLocaleString('zh-TW') + ' 點 · '
            : error
              ? ''
              : '讀取餘額中 · ')}
        方案與點數
      </Link>
    </div>
  )
}

type Feature = PlanEntitlements['features'][number]
const labels: Record<Feature, string> = {
  floorplan_extract: '平面圖辨識',
  photo_to_3d: '照片重建',
  video_to_3d: '影片重建',
  astra_model: '高品質 3D 模型',
  hq_render: '高畫質渲染',
  export_elevation_dxf: '立面圖 DXF 匯出',
}
export function useCost(feature: Feature) {
  const { enabled, account, error } = useWallet()
  const cost = account?.featureCosts[feature]
  let reason = ''
  if (enabled) {
    if (!account || cost == null) reason = error || '讀取點數中…'
    else if (!account.entitlements.features.includes(feature)) reason = '目前方案未開放此功能'
    else if (account.balance < cost) reason = '點數不足，還差 ' + (cost - account.balance) + ' 點'
  }
  return {
    blocked: !!reason,
    label: !enabled ? ' · 0 點' : cost != null ? ' · ' + cost + ' 點' : '',
    notice: reason && (
      <p className="credit-note">
        {reason} <Link to="/pricing">查看方案</Link>
      </p>
    ),
  }
}

export function hostedCheckout({ actionUrl, method, fields }: CheckoutResponse) {
  const url = new URL(actionUrl)
  if (url.protocol !== 'https:') throw new ApiError('付款連結無效。', 0, 'CHECKOUT_URL')
  if (method === 'REDIRECT') return location.assign(url.href)
  const form = document.createElement('form')
  form.method = 'POST'
  form.action = url.href
  for (const [name, value] of Object.entries(fields)) {
    const input = document.createElement('input')
    input.type = 'hidden'
    input.name = name
    input.value = value
    form.append(input)
  }
  document.body.append(form)
  HTMLFormElement.prototype.submit.call(form)
  form.remove()
}

const number = (n: number) => n.toLocaleString('zh-TW')
export default function Pricing() {
  const { token, enabled, account } = useWallet()
  const [pricing, setPricing] = useState<PricingResponse>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  useEffect(() => {
    api
      .pricing()
      .then(setPricing)
      .catch((e) => setError(message(e)))
  }, [])
  async function buy(product: Product) {
    if (!token) return
    setBusy(product.id)
    setError('')
    try {
      hostedCheckout(await api.checkout(product.id, token))
    } catch (e) {
      setError(message(e))
      setBusy('')
    }
  }
  if (!pricing) return <p role={error ? 'alert' : 'status'}>{error || '讀取方案中…'}</p>
  const active = enabled && pricing.billingEnabled
  function checkout(product: Product) {
    return (
      <button disabled={!active || !token || !!busy} onClick={() => buy(product)}>
        {busy === product.id ? '前往付款中…' : '前往結帳'} <ExternalLink />
      </button>
    )
  }
  return (
    <main className="pricing">
      <h1>方案與點數</h1>
      <p>
        {active
          ? '點數帳戶僅限此瀏覽器使用，清除網站資料將失去存取權。付款由 ' +
            pricing.paymentProvider +
            ' 處理。'
          : '試行期間 AI 功能不扣點，暫未開放購買。以下為預定價格。'}
      </p>
      {error && <p role="alert">{error}</p>}
      <h3>AI 功能 · 每次用量</h3>
      <div className="price-grid rates">
        {Object.entries(account?.featureCosts ?? pricing.featureCosts).map(([key, cost]) => (
          <div key={key}>
            {labels[key as Feature] ?? key} <strong>{cost} 點</strong>
          </div>
        ))}
      </div>
      <h3>
        使用方案 <span>一次購買，期滿後不自動續約</span>
      </h3>
      <div className="price-grid">
        {pricing.plans.map((plan) => {
          const product = pricing.products.find((p) => p.kind === 'subscription' && p.plan === plan.id)
          return (
            <article key={plan.id} className={account?.plan === plan.id ? 'current' : ''}>
              <h3>
                {plan.nameZh} {account?.plan === plan.id && <small>目前方案</small>}
              </h3>
              <strong>
                NT${number(product?.amountTwd ?? plan.priceTwdMonthly)}{' '}
                <span>／{product?.periodDays ? product.periodDays + ' 天' : '月'}</span>
              </strong>
              <p>
                每月 {number(plan.monthlyCredits)} 點 · 同時 {plan.maxConcurrentJobs ?? 1} 項工作
                <br />
                {plan.commercialUse ? '可商用' : '個人使用'} ·{' '}
                {plan.watermarkExports ? '匯出含浮水印' : '匯出無浮水印'}
              </p>
              {product && checkout(product)}
            </article>
          )
        })}
      </div>
      <h3>
        加購點數 <span>單次購買</span>
      </h3>
      <div className="price-grid">
        {pricing.products
          .filter((p) => p.kind === 'credits')
          .map((p) => (
            <article className="pack" key={p.id}>
              <div>
                <h3>{p.nameZh}</h3>
                <strong>NT${number(p.amountTwd)}</strong>
              </div>
              {checkout(p)}
            </article>
          ))}
      </div>
    </main>
  )
}
