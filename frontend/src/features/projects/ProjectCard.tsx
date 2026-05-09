import React, { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { FolderOpen, Trash2, MoreVertical, Copy } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import { zhTW } from 'date-fns/locale'
import { cn } from '@/lib/cn'
import type { ProjectRead } from '@/types/api'

interface ProjectCardProps {
  project: ProjectRead
  onDelete: (id: string) => void
  onDuplicate?: (id: string) => void
}

export default function ProjectCard({ project, onDelete, onDuplicate }: ProjectCardProps) {
  const navigate = useNavigate()
  const [menuOpen, setMenuOpen] = useState(false)
  const [deleteConfirm, setDeleteConfirm] = useState(false)

  const updatedAt = formatDistanceToNow(new Date(project.updated_at), {
    addSuffix: true,
    locale: zhTW,
  })

  function handleOpen() {
    navigate(`/editor/${project.id}`)
  }

  function handleDeleteClick(e: React.MouseEvent) {
    e.stopPropagation()
    if (deleteConfirm) {
      onDelete(project.id)
    } else {
      setDeleteConfirm(true)
      // Reset after 3s if user doesn't confirm
      setTimeout(() => setDeleteConfirm(false), 3000)
    }
    setMenuOpen(false)
  }

  function handleDuplicateClick(e: React.MouseEvent) {
    e.stopPropagation()
    setMenuOpen(false)
    onDuplicate?.(project.id)
  }

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={handleOpen}
      onKeyDown={(e) => e.key === 'Enter' && handleOpen()}
      className={cn(
        'group relative flex cursor-pointer flex-col rounded-2xl bg-surface shadow-card',
        'border border-border transition-all duration-200',
        'hover:-translate-y-0.5 hover:shadow-card-hover focus:outline-none focus:ring-2 focus:ring-primary/30',
      )}
    >
      {/* Thumbnail */}
      <div className="relative h-44 overflow-hidden rounded-t-2xl bg-gray-100">
        {project.thumbnail_url ? (
          <img
            src={project.thumbnail_url}
            alt={project.name}
            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
          />
        ) : (
          <div className="flex h-full w-full items-center justify-center">
            <div className="flex flex-col items-center gap-2 text-gray-300">
              <svg
                width="48"
                height="48"
                viewBox="0 0 48 48"
                fill="none"
                className="opacity-60"
              >
                <rect x="6" y="20" width="36" height="22" rx="2" stroke="currentColor" strokeWidth="2" />
                <path d="M4 22L24 8L44 22" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
                <rect x="18" y="30" width="12" height="12" rx="1" stroke="currentColor" strokeWidth="1.5" />
              </svg>
              <span className="text-xs font-medium">尚無預覽圖</span>
            </div>
          </div>
        )}

        {/* Hover overlay */}
        <div
          className={cn(
            'absolute inset-0 flex items-center justify-center gap-3',
            'bg-black/0 opacity-0 transition-all duration-200',
            'group-hover:bg-black/30 group-hover:opacity-100',
          )}
        >
          <button
            onClick={(e) => { e.stopPropagation(); handleOpen() }}
            className="flex items-center gap-1.5 rounded-lg bg-white px-3.5 py-2 text-sm font-medium text-text shadow-md transition-transform hover:scale-105 active:scale-95"
          >
            <FolderOpen size={15} />
            開啟
          </button>
        </div>
      </div>

      {/* Info row */}
      <div className="flex items-start justify-between gap-2 p-4">
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-sm font-semibold text-text">{project.name}</h3>
          <p className="mt-0.5 text-xs text-text-muted">{updatedAt}</p>
        </div>

        {/* Options menu */}
        <div className="relative shrink-0">
          <button
            onClick={(e) => { e.stopPropagation(); setMenuOpen((v) => !v) }}
            className={cn(
              'flex h-7 w-7 items-center justify-center rounded-md text-gray-400',
              'transition-colors hover:bg-gray-100 hover:text-gray-600',
              menuOpen && 'bg-gray-100 text-gray-600',
            )}
          >
            <MoreVertical size={15} />
          </button>

          {menuOpen && (
            <>
              {/* Backdrop */}
              <div
                className="fixed inset-0 z-10"
                onClick={(e) => { e.stopPropagation(); setMenuOpen(false) }}
              />
              {/* Menu */}
              <div className="absolute right-0 z-20 mt-1 w-40 overflow-hidden rounded-xl border border-border bg-surface py-1 shadow-panel animate-fade-in">
                {onDuplicate && (
                  <button
                    onClick={handleDuplicateClick}
                    className="flex w-full items-center gap-2.5 px-3.5 py-2 text-sm text-text hover:bg-gray-50"
                  >
                    <Copy size={14} className="text-text-muted" />
                    複製專案
                  </button>
                )}
                <button
                  onClick={handleDeleteClick}
                  className={cn(
                    'flex w-full items-center gap-2.5 px-3.5 py-2 text-sm',
                    deleteConfirm
                      ? 'bg-red-50 font-medium text-red-600'
                      : 'text-text hover:bg-gray-50',
                  )}
                >
                  <Trash2 size={14} className={deleteConfirm ? 'text-red-500' : 'text-text-muted'} />
                  {deleteConfirm ? '確認刪除？' : '刪除專案'}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}
