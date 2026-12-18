import type { AuditResult } from '../SpatialAudit'
import type {
  CustomFurnitureItem,
  AccountResponse,
  CreateAccountResponse,
  CheckoutResponse,
  CrossCheck,
  JobResponse,
  LayoutRequest,
  LayoutResponse,
  OrderResponse,
  PricingResponse,
  CatalogFacets,
  CatalogPage,
  CatalogItem,
  ConfigResponse,
  CreateProjectResponse,
  ExtractRequest,
  ExtractResponse,
  ImageInfo,
  PlanV1,
  ProjectResponse,
  SaveProjectResponse,
  ScanResponse,
} from './plan/types.gen'

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly currentVersion?: number,
  ) {
    super(message)
  }
}
export function message(e: unknown) {
  return e instanceof ApiError ? e.message : '無法連線，請檢查網路及伺服器後重試。'
}

const prefix = 'homebody.project.'
export function recent() {
  try {
    return Object.keys(localStorage)
      .filter((k) => k.startsWith(prefix))
      .map((key) => {
        const id = key.slice(prefix.length)
        const [at, name] = localStorage.getItem(key)!.split(/\n(.*)/s)
        return { id, name, at }
      })
      .sort((a, b) => b.at.localeCompare(a.at))
  } catch {
    return []
  }
}

type Options = { method?: string; body?: BodyInit; headers?: Record<string, string>; signal?: AbortSignal }
async function request<T>(path: string, opts: Options = {}, id?: string, binary = false): Promise<T> {
  const headers = { ...opts.headers }
  if (id !== undefined) {
    const token = localStorage.getItem('homebody.token.' + id)
    if (!token || !/^[a-zA-Z0-9_-]{8,40}$/.test(id))
      throw new ApiError('這個瀏覽器沒有專案編輯權杖，請使用原本的瀏覽器開啟。', 401, 'AUTH_REQUIRED')
    headers['X-Edit-Token'] = token
  }
  const response = await fetch('/api' + (id === undefined ? '' : '/projects/' + id) + path, {
    ...opts,
    headers,
    redirect: 'error',
  })
  if (!response.ok) {
    const err = (await response.json().catch(() => null))?.error
    throw new ApiError(
      err?.message || '請求失敗，請稍後重試。',
      response.status,
      err?.code,
      err?.currentVersion,
    )
  }
  if (response.status === 204) return undefined as T
  return binary ? ((await response.blob()) as T) : response.json()
}
const json = (body: unknown, method = 'POST') => ({
  body: JSON.stringify(body),
  method,
  headers: { 'Content-Type': 'application/json' },
})
function wallet(token?: string): Record<string, string> {
  return token ? { 'X-Account-Token': token } : {}
}
export type FurnitureDetails = Omit<CustomFurnitureItem, 'id' | 'createdAt' | 'modelUsed' | 'vertexCount'>
export type PhotoPrep = {
  prepId: string
  analysis: FurnitureDetails & {
    found: boolean
    bbox: number[]
    notes?: string
  }
}
const photoUrl = async (id: string, path: string) =>
  URL.createObjectURL(await request<Blob>(path, {}, id, true))
export type PlannerTurn = { role: 'user' | 'assistant'; content: string }
export type PlannerProposal = {
  id: string
  title: string
  styleTag: string
  summary: string
  plan: PlanV1
  auditSummary: Pick<AuditResult, 'score' | 'issueCount' | 'criticalCount'>
}
export type PlannerChat = {
  plan: PlanV1
  message: string
  history?: PlannerTurn[]
  mode?: 'auto' | 'propose' | 'refine'
}
export const api = {
  plannerChat: (id: string, body: PlannerChat) =>
    request<{ reply: string; proposals: PlannerProposal[] }>('/planner/chat', json(body), id),
  plannerAudit: (id: string, plan: PlanV1) => request<AuditResult>('/planner/audit', json({ plan }), id),
  plannerAutofix: (id: string, plan: PlanV1) =>
    request<{
      plan: PlanV1
      changes: string[]
      summary: string
      audit: AuditResult
    }>('/planner/autofix', json({ plan }), id),
  photo3dConfig: () => request<{ enabled: boolean }>('/photo3d/config'),
  preparePhoto3D: (id: string, file: File, token?: string) => {
    const body = new FormData()
    body.append('file', file)
    return request<PhotoPrep>('/photo3d/prepare', { method: 'POST', headers: wallet(token), body }, id)
  },
  generatePhoto3D: (id: string, input: FurnitureDetails & { prepId: string }, token?: string) => {
    const opts = json(input)
    return request<JobResponse>(
      '/photo3d/generate',
      { ...opts, headers: { ...opts.headers, ...wallet(token) } },
      id,
    )
  },
  listCustomFurniture: (id: string) => request<CustomFurnitureItem[]>('/custom-furniture', {}, id),
  deleteCustomFurniture: (id: string, key: string) =>
    request<void>('/custom-furniture/' + encodeURIComponent(key), { method: 'DELETE' }, id),
  customFurnitureGlbBlob: (id: string, key: string) =>
    request<Blob>('/custom-furniture/' + encodeURIComponent(key) + '/model.glb', {}, id, true),
  customFurnitureThumbUrl: (id: string, key: string) =>
    photoUrl(id, '/custom-furniture/' + encodeURIComponent(key) + '/thumbnail.png'),
  photo3dPrepImageUrl: (id: string, key: string) =>
    photoUrl(id, '/photo3d/preps/' + encodeURIComponent(key) + '/image'),
  createAccount: () => request<CreateAccountResponse>('/accounts', { method: 'POST' }),
  account: (token: string) => request<AccountResponse>('/accounts/me', { headers: wallet(token) }),
  order: (id: string, token: string, signal: AbortSignal) =>
    request<OrderResponse>('/billing/orders/' + encodeURIComponent(id), { headers: wallet(token), signal }),
  pricing: () => request<PricingResponse>('/billing/pricing'),
  checkout: (productId: string, token: string) => {
    const opts = json({ productId })
    return request<CheckoutResponse>('/billing/checkout', {
      ...opts,
      headers: { ...opts.headers, ...wallet(token) },
    })
  },
  reconstruct(id: string, files: File[], notes: string, token?: string) {
    const body = new FormData()
    for (const file of files) body.append('files', file)
    if (notes.trim()) body.append('notes', notes.trim())
    return request<JobResponse>('/reconstructions', { method: 'POST', body, headers: wallet(token) }, id)
  },
  autolayout(id: string, body: LayoutRequest, version: number, token?: string) {
    const opts = json(body)
    const headers = {
      ...opts.headers,
      ...wallet(token),
      'Idempotency-Key': crypto.randomUUID(),
      'If-Match': '"' + version + '"',
    }
    return request<LayoutResponse>('/autolayout', { ...opts, headers }, id)
  },
  model3d(id: string, token?: string) {
    const opts = json({ useImage: true })
    return request<JobResponse>('/model3d', { ...opts, headers: { ...opts.headers, ...wallet(token) } }, id)
  },
  jobs: (id: string, signal?: AbortSignal, token?: string) =>
    request<JobResponse[]>('/jobs', { signal, headers: wallet(token) }, id),
  job: (id: string, jobId: string, signal?: AbortSignal, token?: string) =>
    request<JobResponse>('/jobs/' + encodeURIComponent(jobId), { signal, headers: wallet(token) }, id),
  crosscheck: (id: string, jobId: string, token?: string) =>
    request<CrossCheck>(
      '/jobs/' + encodeURIComponent(jobId) + '/crosscheck',
      { method: 'POST', headers: wallet(token) },
      id,
    ),
  asset: (id: string, assetId: string, signal?: AbortSignal, token?: string) =>
    request<Blob>('/assets/' + encodeURIComponent(assetId), { signal, headers: wallet(token) }, id, true),
  config: () => request<ConfigResponse>('/config'),
  async create(name: string, code: string, token?: string) {
    try {
      localStorage.getItem(prefix)
    } catch {
      throw new ApiError('請允許瀏覽器儲存專案編輯權杖後再試。', 0, 'STORAGE')
    }
    const opts: Options = json({ name })
    Object.assign(opts.headers!, wallet(token))
    if (code) opts.headers!['X-Access-Code'] = code
    const project = await request<CreateProjectResponse>('/projects', opts)
    try {
      localStorage.setItem('homebody.token.' + project.id, project.editToken)
      localStorage.setItem(prefix + project.id, Date.now() + '\n' + name)
    } catch {
      throw new ApiError('請允許瀏覽器儲存專案編輯權杖後再試。', 0, 'STORAGE')
    }
    return project
  },
  async remove(id: string) {
    await request<void>('', { method: 'DELETE' }, id)
    localStorage.removeItem('homebody.token.' + id)
    localStorage.removeItem(prefix + id)
  },
  project: (id: string) => request<ProjectResponse>('', {}, id),
  save: (plan: PlanV1, version: number) =>
    request<SaveProjectResponse>('', json({ version, plan }, 'PUT'), plan.id),
  image: (id: string) => request<Blob>('/image', {}, id, true),
  upload: (id: string, file: Blob, signal: AbortSignal) =>
    request<ImageInfo>(
      '/image',
      { method: 'PUT', body: file, headers: { 'Content-Type': file.type }, signal },
      id,
    ),
  extract: (id: string, body: ExtractRequest = {}, signal?: AbortSignal, token?: string) => {
    const opts = json(body)
    return request<ExtractResponse>(
      '/extract',
      { ...opts, headers: { ...opts.headers, ...wallet(token) }, signal },
      id,
    )
  },
  scan: (id: string, file: Blob, version: number, signal: AbortSignal) =>
    request<ScanResponse>(
      '/scan?version=' + version,
      { method: 'POST', body: file, headers: { 'Content-Type': 'application/octet-stream' }, signal },
      id,
    ),
  facets: () => request<CatalogFacets>('/catalog/facets'),
  item: (id: string) => request<CatalogItem>('/catalog/' + encodeURIComponent(id)),
  catalog: (filters: Record<string, string>, signal?: AbortSignal) => {
    const params = new URLSearchParams()
    for (const [k, v] of Object.entries(filters)) if (v) params.set(k, v)
    return request<CatalogPage>('/catalog?' + params, { signal })
  },
}

export function download(name: string, content: string, type: string) {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 30000)
}
