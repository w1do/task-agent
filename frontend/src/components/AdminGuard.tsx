import type { ReactNode } from 'react'
import { Navigate } from '@tanstack/react-router'

import { ApiError } from '@/api'
import { useAuth } from '@/auth/AuthProvider'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'

export function AdminGuard({ children }: { children: ReactNode }) {
  const { token, isLoading, isSuperadmin } = useAuth()
  if (!token) {
    return <Navigate to="/login" />
  }
  if (isLoading) {
    return <LoadingBlock label="Проверка прав…" />
  }
  if (!isSuperadmin) {
    return (
      <ErrorAlert
        error={new ApiError(403, 'FORBIDDEN', 'Требуются права супер-администратора')}
        title="Доступ запрещён"
      />
    )
  }
  return <>{children}</>
}
