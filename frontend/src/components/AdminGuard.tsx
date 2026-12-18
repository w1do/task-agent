import type { ReactNode } from 'react'
import { Navigate } from '@tanstack/react-router'

import { ApiError } from '@/api'
import { useAuth } from '@/auth/AuthProvider'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { useT } from '@/i18n'

export function AdminGuard({ children }: { children: ReactNode }) {
  const t = useT()
  const { token, isLoading, isSuperadmin } = useAuth()
  if (!token) {
    return <Navigate to="/login" />
  }
  if (isLoading) {
    return <LoadingBlock label={t.admin.guardChecking} />
  }
  if (!isSuperadmin) {
    return (
      <ErrorAlert
        error={new ApiError(403, 'FORBIDDEN', t.errors.forbidden)}
        title={t.errors.accessDenied}
      />
    )
  }
  return <>{children}</>
}
