import React from 'react'
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom'
import * as Toast from '@radix-ui/react-toast'
import { getToken } from '@/lib/api'

// Pages
import LoginPage from '@/pages/LoginPage'
import RegisterPage from '@/pages/RegisterPage'
import ProjectListPage from '@/features/projects/ProjectListPage'

// Lazy-loaded heavy pages
const EditorPage = React.lazy(() => import('@/pages/EditorPage'))
const SharedViewerPage = React.lazy(() => import('@/pages/SharedViewerPage'))

// ── Protected route ───────────────────────────────────────────────────────────

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const location = useLocation()
  const token = getToken()

  if (!token) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  return <>{children}</>
}

// ── App ───────────────────────────────────────────────────────────────────────

export default function App() {
  return (
    <Toast.Provider swipeDirection="right" duration={4000}>
      <BrowserRouter>
        <React.Suspense
          fallback={
            <div className="flex h-screen items-center justify-center bg-background">
              <div className="flex flex-col items-center gap-3">
                <div className="h-8 w-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
                <p className="text-sm text-text-muted">載入中…</p>
              </div>
            </div>
          }
        >
          <Routes>
            {/* Public */}
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/shared/:shareToken" element={<SharedViewerPage />} />

            {/* Protected */}
            <Route
              path="/projects"
              element={
                <ProtectedRoute>
                  <ProjectListPage />
                </ProtectedRoute>
              }
            />
            <Route
              path="/editor/:projectId"
              element={
                <ProtectedRoute>
                  <EditorPage />
                </ProtectedRoute>
              }
            />

            {/* Default */}
            <Route path="/" element={<Navigate to="/projects" replace />} />
            <Route path="*" element={<Navigate to="/projects" replace />} />
          </Routes>
        </React.Suspense>
      </BrowserRouter>

      {/* Toast viewport */}
      <Toast.Viewport className="fixed bottom-4 right-4 z-[9999] flex max-h-screen w-full max-w-sm flex-col gap-2 p-4" />
    </Toast.Provider>
  )
}
