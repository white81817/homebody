import type { ReactNode } from 'react'
import { clsx } from 'clsx'
import { twMerge } from 'tailwind-merge'

function cn(...inputs: Parameters<typeof clsx>) {
  return twMerge(clsx(...inputs))
}

export interface AppLayoutProps {
  children: ReactNode
  className?: string
}

/**
 * AppLayout – consistent page wrapper used by top-level pages such as
 * ProjectListPage. Provides a full-height flex column with a neutral
 * background so pages can slot in their own header/content/footer.
 */
export function AppLayout({ children, className }: AppLayoutProps) {
  return (
    <div
      className={cn(
        'flex min-h-screen flex-col bg-gray-50 text-gray-900 antialiased',
        className,
      )}
    >
      {children}
    </div>
  )
}
