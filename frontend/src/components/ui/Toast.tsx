import * as RadixToast from '@radix-ui/react-toast'
import { CheckCircle, XCircle, Info, AlertTriangle, X } from 'lucide-react'
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

// ── Types ─────────────────────────────────────────────────────────────────────

export type ToastType = 'success' | 'error' | 'info' | 'warning'

export interface ToastMessage {
  id: string
  type: ToastType
  title: string
  description?: string
  duration?: number
}

interface ToastContextValue {
  toast: (opts: Omit<ToastMessage, 'id'>) => void
  dismiss: (id: string) => void
}

// ── Context ───────────────────────────────────────────────────────────────────

const ToastContext = createContext<ToastContextValue | null>(null)

// ── Icons & styles ────────────────────────────────────────────────────────────

const typeConfig: Record<
  ToastType,
  { icon: typeof CheckCircle; iconClass: string; barClass: string }
> = {
  success: {
    icon: CheckCircle,
    iconClass: 'text-green-500',
    barClass: 'bg-green-500',
  },
  error: {
    icon: XCircle,
    iconClass: 'text-red-500',
    barClass: 'bg-red-500',
  },
  info: {
    icon: Info,
    iconClass: 'text-blue-500',
    barClass: 'bg-blue-500',
  },
  warning: {
    icon: AlertTriangle,
    iconClass: 'text-yellow-500',
    barClass: 'bg-yellow-500',
  },
}

// ── Individual Toast item ─────────────────────────────────────────────────────

function ToastItem({
  msg,
  onDismiss,
}: {
  msg: ToastMessage
  onDismiss: (id: string) => void
}) {
  const cfg = typeConfig[msg.type]
  const Icon = cfg.icon

  return (
    <RadixToast.Root
      duration={msg.duration ?? 4000}
      onOpenChange={(open) => {
        if (!open) onDismiss(msg.id)
      }}
      className={cn(
        'group pointer-events-auto relative flex w-full items-start gap-3 overflow-hidden rounded-lg bg-white p-4 shadow-lg ring-1 ring-black/5',
        'data-[state=open]:animate-in data-[state=closed]:animate-out',
        'data-[state=closed]:fade-out-80 data-[state=closed]:slide-out-to-right-full',
        'data-[state=open]:slide-in-from-top-full data-[state=open]:sm:slide-in-from-bottom-full',
        'transition-all duration-300',
      )}
    >
      {/* Colored left bar */}
      <div className={cn('absolute left-0 top-0 h-full w-1 rounded-l-lg', cfg.barClass)} />

      <div className="ml-1 flex-shrink-0 pt-0.5">
        <Icon className={cn('h-5 w-5', cfg.iconClass)} aria-hidden="true" />
      </div>

      <div className="flex-1 min-w-0">
        <RadixToast.Title className="text-sm font-semibold text-gray-900">
          {msg.title}
        </RadixToast.Title>
        {msg.description && (
          <RadixToast.Description className="mt-0.5 text-sm text-gray-500">
            {msg.description}
          </RadixToast.Description>
        )}
      </div>

      <RadixToast.Close
        onClick={() => onDismiss(msg.id)}
        className="flex-shrink-0 rounded p-0.5 text-gray-400 hover:text-gray-600 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
        aria-label="關閉通知"
      >
        <X className="h-4 w-4" />
      </RadixToast.Close>
    </RadixToast.Root>
  )
}

// ── Provider ──────────────────────────────────────────────────────────────────

export function ToastProvider({ children }: { children: ReactNode }) {
  const [messages, setMessages] = useState<ToastMessage[]>([])
  const counterRef = useRef(0)

  const toast = useCallback((opts: Omit<ToastMessage, 'id'>) => {
    const id = `toast-${++counterRef.current}`
    setMessages((prev) => [...prev, { ...opts, id }])
  }, [])

  const dismiss = useCallback((id: string) => {
    setMessages((prev) => prev.filter((m) => m.id !== id))
  }, [])

  return (
    <ToastContext.Provider value={{ toast, dismiss }}>
      <RadixToast.Provider swipeDirection="right">
        {children}

        {messages.map((msg) => (
          <ToastItem key={msg.id} msg={msg} onDismiss={dismiss} />
        ))}

        <RadixToast.Viewport className="fixed bottom-0 right-0 z-[200] flex max-h-screen w-full max-w-sm flex-col gap-2 p-4 sm:bottom-4 sm:right-4" />
      </RadixToast.Provider>
    </ToastContext.Provider>
  )
}

// ── Hook ──────────────────────────────────────────────────────────────────────

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext)
  if (!ctx) {
    throw new Error('useToast must be used inside <ToastProvider>')
  }
  return ctx
}
