import { useEffect, useRef } from 'react'
import { Navigate, Outlet } from '@tanstack/react-router'

import { usersApi } from '@/api'
import { useNavigation } from '@/api/hooks'
import { useAuth } from '@/auth/AuthProvider'
import { LoadingBlock } from '@/components/LoadingBlock'
import { SidebarNav } from '@/components/SidebarNav'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'

export function AppShell() {
  const { token, actor, isLoading, isSuperadmin, logout } = useAuth()
  const navigation = useNavigation()
  const { t, locale, toggleLocale } = useI18n()
  const syncedLocale = useRef<string | null>(null)

  useEffect(() => {
    if (!actor?.user_id || !isSuperadmin || syncedLocale.current === locale) {
      return
    }
    syncedLocale.current = locale
    void usersApi.setLocale(actor.user_id, locale).catch(() => undefined)
  }, [actor?.user_id, isSuperadmin, locale])

  if (!token) {
    return <Navigate to="/login" />
  }

  return (
    <div className="min-h-screen bg-background p-2 text-foreground sm:p-3">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-primary focus:px-3 focus:py-2 focus:text-primary-foreground"
      >
        {t.app.skipToContent}
      </a>
      <div className="flex min-h-[calc(100vh-1rem)] overflow-hidden rounded-window border border-border bg-card shadow-[0_0_80px_rgba(182,242,58,0.06)]">
        <aside className="hidden w-14 shrink-0 border-r border-border bg-sidebar md:block">
          <SidebarNav
            menu={navigation.data?.menu ?? []}
            isSuperadmin={isSuperadmin}
            loading={navigation.isLoading}
          />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex h-12 items-center justify-between border-b border-border bg-card/90 px-4 backdrop-blur sm:px-6">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <span className="font-semibold text-foreground md:hidden">{t.app.brand}</span>
              <span>{actor?.email ?? ''}</span>
              {isSuperadmin ? (
                <Badge variant="secondary">{t.app.superadmin}</Badge>
              ) : null}
            </div>
            <div className="flex items-center gap-2">
              <Button
                variant="ghost"
                size="sm"
                aria-label={t.app.switchLanguage}
                onClick={toggleLocale}
              >
                {t.app.switchLanguageShort}
              </Button>
              <Button variant="ghost" size="sm" onClick={logout}>
                {t.app.logout}
              </Button>
            </div>
          </header>
          <main id="main-content" className="mx-auto w-full max-w-[1400px] flex-1 p-4 sm:p-6">
            {isLoading ? <LoadingBlock label={t.app.sessionCheck} /> : <Outlet />}
          </main>
        </div>
      </div>
    </div>
  )
}
