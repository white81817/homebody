import React, { useState } from 'react'
import { Link, useNavigate, useLocation } from 'react-router-dom'
import { Eye, EyeOff, LogIn } from 'lucide-react'
import { authApi, setToken } from '@/lib/api'
import { cn } from '@/lib/cn'

interface FormState {
  email: string
  password: string
}

interface FormErrors {
  email?: string
  password?: string
  general?: string
}

export default function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: { pathname: string } })?.from?.pathname ?? '/projects'

  const [form, setForm] = useState<FormState>({ email: '', password: '' })
  const [errors, setErrors] = useState<FormErrors>({})
  const [loading, setLoading] = useState(false)
  const [showPassword, setShowPassword] = useState(false)

  function validate(): boolean {
    const errs: FormErrors = {}
    if (!form.email) errs.email = '請輸入電子郵件'
    else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) errs.email = '電子郵件格式不正確'
    if (!form.password) errs.password = '請輸入密碼'
    setErrors(errs)
    return Object.keys(errs).length === 0
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!validate()) return

    setLoading(true)
    setErrors({})

    try {
      const token = await authApi.login({ email: form.email, password: form.password })
      setToken(token.access_token)
      navigate(from, { replace: true })
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status
      if (status === 401) {
        setErrors({ general: '電子郵件或密碼不正確，請重新確認。' })
      } else {
        setErrors({ general: '登入失敗，請稍後再試。' })
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-sm">
        {/* Logo */}
        <div className="mb-8 text-center">
          <div className="mb-3 inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-primary text-3xl shadow-md">
            🏠
          </div>
          <h1 className="text-2xl font-bold text-text">歡迎回來</h1>
          <p className="mt-1 text-sm text-text-muted">登入以繼續使用 Homebody</p>
        </div>

        {/* Card */}
        <div className="rounded-2xl bg-surface p-8 shadow-panel">
          <form onSubmit={handleSubmit} noValidate className="space-y-5">
            {/* General error */}
            {errors.general && (
              <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-600">
                {errors.general}
              </div>
            )}

            {/* Email */}
            <div className="space-y-1.5">
              <label htmlFor="email" className="block text-sm font-medium text-text">
                電子郵件
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                value={form.email}
                onChange={(e) => setForm({ ...form, email: e.target.value })}
                placeholder="you@example.com"
                className={cn(
                  'block w-full rounded-lg border px-3.5 py-2.5 text-sm text-text placeholder:text-gray-400',
                  'outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/20',
                  errors.email ? 'border-red-400 bg-red-50' : 'border-border bg-white',
                )}
              />
              {errors.email && (
                <p className="text-xs text-red-500">{errors.email}</p>
              )}
            </div>

            {/* Password */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label htmlFor="password" className="block text-sm font-medium text-text">
                  密碼
                </label>
              </div>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="current-password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  className={cn(
                    'block w-full rounded-lg border py-2.5 pl-3.5 pr-10 text-sm text-text placeholder:text-gray-400',
                    'outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/20',
                    errors.password ? 'border-red-400 bg-red-50' : 'border-border bg-white',
                  )}
                />
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => setShowPassword((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {errors.password && (
                <p className="text-xs text-red-500">{errors.password}</p>
              )}
            </div>

            {/* Submit */}
            <button
              type="submit"
              disabled={loading}
              className={cn(
                'flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-white',
                'transition-all hover:bg-primary-700 focus:outline-none focus:ring-2 focus:ring-primary/40',
                'disabled:cursor-not-allowed disabled:opacity-60',
              )}
            >
              {loading ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" />
              ) : (
                <LogIn size={16} />
              )}
              {loading ? '登入中…' : '登入'}
            </button>
          </form>
        </div>

        {/* Register link */}
        <p className="mt-6 text-center text-sm text-text-muted">
          還沒有帳號？{' '}
          <Link
            to="/register"
            className="font-medium text-primary hover:text-primary-700 hover:underline"
          >
            立即註冊
          </Link>
        </p>
      </div>
    </div>
  )
}
