import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Eye, EyeOff, UserPlus } from 'lucide-react'
import { authApi } from '@/lib/api'
import { cn } from '@/lib/cn'

interface FormState {
  full_name: string
  email: string
  password: string
  confirm_password: string
}

interface FormErrors {
  full_name?: string
  email?: string
  password?: string
  confirm_password?: string
  general?: string
}

export default function RegisterPage() {
  const navigate = useNavigate()

  const [form, setForm] = useState<FormState>({
    full_name: '',
    email: '',
    password: '',
    confirm_password: '',
  })
  const [errors, setErrors] = useState<FormErrors>({})
  const [loading, setLoading] = useState(false)
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirm, setShowConfirm] = useState(false)

  function validate(): boolean {
    const errs: FormErrors = {}

    if (!form.full_name.trim()) {
      errs.full_name = '請輸入姓名'
    } else if (form.full_name.trim().length < 2) {
      errs.full_name = '姓名至少需要 2 個字元'
    }

    if (!form.email) {
      errs.email = '請輸入電子郵件'
    } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) {
      errs.email = '電子郵件格式不正確'
    }

    if (!form.password) {
      errs.password = '請輸入密碼'
    } else if (form.password.length < 8) {
      errs.password = '密碼至少需要 8 個字元'
    } else if (!/\d/.test(form.password)) {
      errs.password = '密碼必須包含至少一個數字'
    }

    if (!form.confirm_password) {
      errs.confirm_password = '請再次輸入密碼'
    } else if (form.password !== form.confirm_password) {
      errs.confirm_password = '兩次輸入的密碼不一致'
    }

    setErrors(errs)
    return Object.keys(errs).length === 0
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    if (!validate()) return

    setLoading(true)
    setErrors({})

    try {
      await authApi.register({
        full_name: form.full_name.trim(),
        email: form.email,
        password: form.password,
      })
      navigate('/login', { state: { registered: true } })
    } catch (err: unknown) {
      const status = (err as { response?: { status?: number } })?.response?.status
      const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
      const detailStr = typeof detail === 'string' ? detail.toLowerCase() : ''

      if (status === 409 || detailStr.includes('email')) {
        setErrors({ email: '此電子郵件已被使用，請換一個或直接登入。' })
      } else {
        setErrors({ general: '註冊失敗，請稍後再試。' })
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
          <h1 className="text-2xl font-bold text-text">建立帳號</h1>
          <p className="mt-1 text-sm text-text-muted">開始打造你的理想居家空間</p>
        </div>

        {/* Card */}
        <div className="rounded-2xl bg-surface p-8 shadow-panel">
          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {/* General error */}
            {errors.general && (
              <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-600">
                {errors.general}
              </div>
            )}

            {/* Full name */}
            <div className="space-y-1.5">
              <label htmlFor="full_name" className="block text-sm font-medium text-text">
                姓名
              </label>
              <input
                id="full_name"
                type="text"
                autoComplete="name"
                value={form.full_name}
                onChange={(e) => setForm({ ...form, full_name: e.target.value })}
                placeholder="王小明"
                className={cn(
                  'block w-full rounded-lg border px-3.5 py-2.5 text-sm text-text placeholder:text-gray-400',
                  'outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/20',
                  errors.full_name ? 'border-red-400 bg-red-50' : 'border-border bg-white',
                )}
              />
              {errors.full_name && (
                <p className="text-xs text-red-500">{errors.full_name}</p>
              )}
            </div>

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
              <label htmlFor="password" className="block text-sm font-medium text-text">
                密碼
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="至少 8 個字元"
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

            {/* Confirm password */}
            <div className="space-y-1.5">
              <label htmlFor="confirm_password" className="block text-sm font-medium text-text">
                確認密碼
              </label>
              <div className="relative">
                <input
                  id="confirm_password"
                  type={showConfirm ? 'text' : 'password'}
                  autoComplete="new-password"
                  value={form.confirm_password}
                  onChange={(e) => setForm({ ...form, confirm_password: e.target.value })}
                  placeholder="再次輸入密碼"
                  className={cn(
                    'block w-full rounded-lg border py-2.5 pl-3.5 pr-10 text-sm text-text placeholder:text-gray-400',
                    'outline-none transition-colors focus:border-primary focus:ring-2 focus:ring-primary/20',
                    errors.confirm_password ? 'border-red-400 bg-red-50' : 'border-border bg-white',
                  )}
                />
                <button
                  type="button"
                  tabIndex={-1}
                  onClick={() => setShowConfirm((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600"
                >
                  {showConfirm ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {errors.confirm_password && (
                <p className="text-xs text-red-500">{errors.confirm_password}</p>
              )}
            </div>

            {/* Submit */}
            <button
              type="submit"
              disabled={loading}
              className={cn(
                'mt-1 flex w-full items-center justify-center gap-2 rounded-lg bg-primary px-4 py-2.5 text-sm font-semibold text-white',
                'transition-all hover:bg-primary-700 focus:outline-none focus:ring-2 focus:ring-primary/40',
                'disabled:cursor-not-allowed disabled:opacity-60',
              )}
            >
              {loading ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent" />
              ) : (
                <UserPlus size={16} />
              )}
              {loading ? '建立中…' : '建立帳號'}
            </button>
          </form>
        </div>

        {/* Login link */}
        <p className="mt-6 text-center text-sm text-text-muted">
          已有帳號？{' '}
          <Link
            to="/login"
            className="font-medium text-primary hover:text-primary-700 hover:underline"
          >
            直接登入
          </Link>
        </p>
      </div>
    </div>
  )
}
