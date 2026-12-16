import type {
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
async function request<T>(path: string, opts: Options = {}, id?: string, image = false): Promise<T> {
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
  return image ? ((await response.blob()) as T) : response.json()
}
const json = (body: unknown, method = 'POST') => ({
  body: JSON.stringify(body),
  method,
  headers: { 'Content-Type': 'application/json' },
})
export const api = {
  config: () => request<ConfigResponse>('/config'),
  async create(name: string, code: string) {
    try {
      localStorage.getItem(prefix)
    } catch {
      throw new ApiError('請允許瀏覽器儲存專案編輯權杖後再試。', 0, 'STORAGE')
    }
    const opts: Options = json({ name })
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
  extract: (id: string, body: ExtractRequest = {}, signal?: AbortSignal) =>
    request<ExtractResponse>('/extract', { ...json(body), signal }, id),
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
