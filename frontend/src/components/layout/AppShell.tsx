import { Outlet, Navigate } from '@tanstack/react-router'

import { useAuth } from '@/auth/AuthProvider'
import { SidebarNav } from '@/components/SidebarNav'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useNavigation } from '@/api/hooks'

export function AppShell() {
  const { token, actor, isLoading, isSuperadmin, logout } = useAuth()
  const navigation = useNavigation()

  if (!token) {
    return <Navigate to="/login" />
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r bg-white md:block">
        <SidebarNav
          menu={navigation.data?.menu ?? []}
          isSuperadmin={isSuperadmin}
          loading={navigation.isLoading}
        />
      </aside>
      <div className="md:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b bg-white/90 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <span className="md:hidden font-semibold text-foreground">CRM</span>
            <span>{actor?.email ?? ''}</span>
            {isSuperadmin ? <Badge variant="secondary">superadmin</Badge> : null}
          </div>
          <Button variant="ghost" size="sm" onClick={logout}>
            Выйти
          </Button>
        </header>
        <main className="mx-auto w-full max-w-[1400px] p-4 sm:p-6">
          {isLoading ? <LoadingBlock label="Проверка сессии…" /> : <Outlet />}
        </main>
      </div>
    </div>
  )
}
