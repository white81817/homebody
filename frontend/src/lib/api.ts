import axios, { type AxiosInstance, type AxiosError } from 'axios'
import type {
  UserRead,
  Token,
  LoginRequest,
  RegisterRequest,
  ProjectRead,
  ProjectDetail,
  ProjectCreate,
  FurnitureRead,
  MaterialRead,
  CatalogList,
  RenderJobRead,
  RenderJobStatus,
  RenderCreate,
} from '@/types/api'
import type { FloorPlan } from '@/types/floorplan'

// ── Token helpers ─────────────────────────────────────────────────────────────

const TOKEN_KEY = 'homebody_access_token'

export const getToken = (): string | null => localStorage.getItem(TOKEN_KEY)
export const setToken = (token: string): void => localStorage.setItem(TOKEN_KEY, token)
export const clearToken = (): void => localStorage.removeItem(TOKEN_KEY)

// ── Axios instance ────────────────────────────────────────────────────────────

const http: AxiosInstance = axios.create({
  baseURL: (import.meta.env.VITE_API_URL as string | undefined) || '',
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30_000,
})

// Attach Bearer token
http.interceptors.request.use((config) => {
  const token = getToken()
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Handle auth errors and optimistic-lock conflicts
http.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response) {
      const status = error.response.status

      if (status === 401) {
        clearToken()
        // Only redirect if not already on auth pages
        const path = window.location.pathname
        if (path !== '/login' && path !== '/register') {
          window.location.href = '/login'
        }
      }

      if (status === 409) {
        // Optimistic lock conflict — fire a custom DOM event so toast can pick it up
        window.dispatchEvent(
          new CustomEvent('homebody:conflict', {
            detail: { message: '版本衝突：此專案已被其他裝置更新，請重新整理後再試。' },
          }),
        )
      }
    }
    return Promise.reject(error)
  },
)

// ── Auth API ──────────────────────────────────────────────────────────────────

export const authApi = {
  async register(data: RegisterRequest): Promise<UserRead> {
    const res = await http.post<UserRead>('/api/v1/auth/register', data)
    return res.data
  },

  async login(data: LoginRequest): Promise<Token> {
    const res = await http.post<Token>('/api/v1/auth/login', data)
    return res.data
  },

  async logout(): Promise<void> {
    await http.post('/api/v1/auth/logout')
    clearToken()
  },

  async me(): Promise<UserRead> {
    const res = await http.get<UserRead>('/api/v1/auth/me')
    return res.data
  },

  async refresh(): Promise<Token> {
    const res = await http.post<Token>('/api/v1/auth/refresh')
    return res.data
  },
}

// ── Projects API ──────────────────────────────────────────────────────────────

export const projectsApi = {
  async list(): Promise<ProjectRead[]> {
    const res = await http.get<ProjectRead[]>('/api/v1/projects')
    return res.data
  },

  async create(data: ProjectCreate): Promise<ProjectDetail> {
    const res = await http.post<ProjectDetail>('/api/v1/projects', data)
    return res.data
  },

  async get(id: string): Promise<ProjectDetail> {
    const res = await http.get<ProjectDetail>(`/api/v1/projects/${id}`)
    return res.data
  },

  async save(id: string, floorPlan: FloorPlan, version: number): Promise<ProjectDetail> {
    const res = await http.put<ProjectDetail>(`/api/v1/projects/${id}`, {
      floor_plan: floorPlan,
      version,
    })
    return res.data
  },

  async updateMeta(id: string, data: Partial<ProjectCreate>): Promise<ProjectRead> {
    const res = await http.patch<ProjectRead>(`/api/v1/projects/${id}`, data)
    return res.data
  },

  async delete(id: string): Promise<void> {
    await http.delete(`/api/v1/projects/${id}`)
  },

  async duplicate(id: string): Promise<ProjectDetail> {
    const res = await http.post<ProjectDetail>(`/api/v1/projects/${id}/duplicate`)
    return res.data
  },

  async getShared(shareToken: string): Promise<ProjectDetail> {
    const res = await http.get<ProjectDetail>(`/api/v1/shared/${shareToken}`)
    return res.data
  },

  async share(id: string): Promise<{ shareToken: string; shareUrl: string }> {
    const res = await http.post<{ share_token: string; share_url: string }>(
      `/api/v1/projects/${id}/share`,
    )
    return { shareToken: res.data.share_token, shareUrl: res.data.share_url }
  },
}

// ── Catalog API ───────────────────────────────────────────────────────────────

export const catalogApi = {
  async getFurniture(params?: {
    category?: string
    search?: string
    page?: number
  }): Promise<CatalogList<FurnitureRead>> {
    const res = await http.get<CatalogList<FurnitureRead>>('/api/v1/catalog/furniture', {
      params: { category: params?.category, q: params?.search, page: params?.page },
    })
    return res.data
  },

  async getFurnitureItem(id: string): Promise<FurnitureRead> {
    const res = await http.get<FurnitureRead>(`/api/v1/catalog/furniture/${id}`)
    return res.data
  },

  async getMaterials(params?: {
    category?: string
    page?: number
  }): Promise<CatalogList<MaterialRead>> {
    const res = await http.get<CatalogList<MaterialRead>>('/api/v1/catalog/materials', {
      params: { category: params?.category, page: params?.page },
    })
    return res.data
  },

  async getMaterial(id: string): Promise<MaterialRead> {
    const res = await http.get<MaterialRead>(`/api/v1/catalog/materials/${id}`)
    return res.data
  },
}

// ── Renders API ───────────────────────────────────────────────────────────────

export const rendersApi = {
  async create(data: RenderCreate): Promise<RenderJobRead> {
    const res = await http.post<RenderJobRead>('/api/v1/renders', data)
    return res.data
  },

  async getStatus(jobId: string): Promise<RenderJobStatus> {
    const res = await http.get<{ status: RenderJobStatus }>(`/api/v1/renders/${jobId}/status`)
    return res.data.status
  },

  async listByProject(projectId: string): Promise<RenderJobRead[]> {
    const res = await http.get<{ items: RenderJobRead[]; total: number }>(`/api/v1/renders`, {
      params: { project_id: projectId },
    })
    return res.data.items ?? []
  },
}

// ── Uploads API ───────────────────────────────────────────────────────────────

export const uploadsApi = {
  async getPresignedUrl(
    filename: string,
    contentType: string,
  ): Promise<{ uploadUrl: string; key: string }> {
    const res = await http.post<{ upload_url: string; key: string }>('/api/v1/uploads/presigned', {
      filename,
      content_type: contentType,
    })
    return { uploadUrl: res.data.upload_url, key: res.data.key }
  },
}

export interface AIFloorPlanResult {
  walls: Array<{ start: [number, number]; end: [number, number]; thickness: number }>
  openings: Array<{ type: string; wall_index: number; position: number }>
  furniture: Array<{ label: string; position: [number, number]; width: number; depth: number }>
  scale_note: string
  confidence: string
}

export const floorplanAiApi = {
  async analyze(file: File): Promise<AIFloorPlanResult> {
    const form = new FormData()
    form.append('file', file)
    const res = await http.post<AIFloorPlanResult>('/api/v1/floorplan/analyze', form, {
      headers: { 'Content-Type': 'multipart/form-data' },
    })
    return res.data
  },
}

export default http
