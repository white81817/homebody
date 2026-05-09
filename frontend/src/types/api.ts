// ── Auth ────────────────────────────────────────────────────────────────────

export interface UserRead {
  id: string
  email: string
  full_name: string
  is_active: boolean
  is_verified: boolean
  created_at: string
  updated_at: string
  avatar_url: string | null
}

export interface Token {
  access_token: string
  token_type: 'bearer'
  expires_in: number
  refresh_token?: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface RegisterRequest {
  email: string
  password: string
  full_name: string
}

// ── Projects ─────────────────────────────────────────────────────────────────

export interface ProjectRead {
  id: string
  name: string
  description: string | null
  thumbnail_url: string | null
  owner_id: string
  is_public: boolean
  share_token: string | null
  created_at: string
  updated_at: string
}

export interface ProjectDetail extends ProjectRead {
  floor_plan: unknown  // raw JSON from backend, cast to FloorPlan on client
  version: number
}

export interface ProjectCreate {
  name: string
  description?: string
  is_public?: boolean
}

// ── Furniture Catalog ─────────────────────────────────────────────────────────

export interface FurnitureRead {
  id: string
  name: string
  category: string
  description: string | null
  tags: string[]
  thumbnail_url: string | null
  model_url: string | null
  width_cm: number
  depth_cm: number
  height_cm: number
  is_active: boolean
  created_at: string
  updated_at: string
}

// ── Material Catalog ──────────────────────────────────────────────────────────

export interface MaterialRead {
  id: string
  name: string
  category: string
  thumbnail_url: string | null
  albedo_map_url: string | null
  normal_map_url: string | null
  roughness_map_url: string | null
  metalness_map_url: string | null
  tiling_u: number
  tiling_v: number
  is_active: boolean
  created_at: string
  updated_at: string
}

// ── Generic paginated list ────────────────────────────────────────────────────

export interface CatalogList<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  has_next: boolean
}

// ── Renders ───────────────────────────────────────────────────────────────────

export type RenderJobStatus =
  | 'pending'
  | 'queued'
  | 'processing'
  | 'completed'
  | 'failed'
  | 'cancelled'

export interface RenderJobRead {
  id: string
  project_id: string
  status: RenderJobStatus
  progress: number       // 0..100
  result_url: string | null
  error_message: string | null
  camera_position: [number, number, number]
  camera_target: [number, number, number]
  width: number
  height: number
  quality: 'draft' | 'standard' | 'high'
  created_at: string
  updated_at: string
  completed_at: string | null
}

export interface RenderCreate {
  project_id: string
  camera_position: [number, number, number]
  camera_target: [number, number, number]
  width?: number
  height?: number
  quality?: 'draft' | 'standard' | 'high'
}

// ── API Error ─────────────────────────────────────────────────────────────────

export interface ApiError {
  status: number
  code: string
  message: string
  detail?: unknown
}
