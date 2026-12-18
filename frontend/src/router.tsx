import { Outlet, createRootRoute, createRoute, createRouter } from '@tanstack/react-router'

import { AdminGuard } from '@/components/AdminGuard'
import { AppShell } from '@/components/layout/AppShell'
import { AuditPage } from '@/pages/AuditPage'
import { DraftDetailPage } from '@/pages/DraftDetailPage'
import { DraftsPage } from '@/pages/DraftsPage'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { ModulesPage } from '@/pages/ModulesPage'
import { SectionPage } from '@/pages/SectionPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { UsersPage } from '@/pages/UsersPage'
import { CollectionBuilderPage } from '@/pages/admin/CollectionBuilderPage'
import { CollectionsAdminPage } from '@/pages/admin/CollectionsAdminPage'
import { useT } from '@/i18n'

function NotFoundPage() {
  const t = useT()
  return (
    <main className="p-8 text-center text-sm text-muted-foreground">
      <h1>{t.app.notFound}</h1>
    </main>
  )
}

const rootRoute = createRootRoute({
  component: () => <Outlet />,
  notFoundComponent: NotFoundPage,
})

const loginRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: '/login',
  component: LoginPage,
})

const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: 'app',
  component: AppShell,
})

const homeRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/',
  component: HomePage,
})

function SectionRouteComponent() {
  const { slug } = sectionRoute.useParams()
  return <SectionPage slug={slug} />
}

const sectionRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/c/$slug',
  validateSearch: (search: Record<string, unknown>): Record<string, unknown> => search,
  component: SectionRouteComponent,
})

const adminRoute = createRoute({
  getParentRoute: () => appRoute,
  path: '/admin',
  component: () => (
    <AdminGuard>
      <Outlet />
    </AdminGuard>
  ),
})

const adminIndexRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/',
  component: CollectionsAdminPage,
})

const adminCollectionsRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/collections',
  component: CollectionsAdminPage,
})

function CollectionBuilderRouteComponent() {
  const { slug } = adminCollectionRoute.useParams()
  return <CollectionBuilderPage slug={slug} />
}

const adminCollectionRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/collections/$slug',
  component: CollectionBuilderRouteComponent,
})

const adminDraftsRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/drafts',
  component: DraftsPage,
})

function DraftDetailRouteComponent() {
  const { draftId } = adminDraftRoute.useParams()
  return <DraftDetailPage draftId={Number(draftId)} />
}

const adminDraftRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/drafts/$draftId',
  component: DraftDetailRouteComponent,
})

const adminUsersRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/users',
  component: UsersPage,
})

const adminModulesRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/modules',
  component: ModulesPage,
})

const adminAuditRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/audit',
  component: AuditPage,
})

const adminSettingsRoute = createRoute({
  getParentRoute: () => adminRoute,
  path: '/settings',
  component: SettingsPage,
})

const routeTree = rootRoute.addChildren([
  loginRoute,
  appRoute.addChildren([
    homeRoute,
    sectionRoute,
    adminRoute.addChildren([
      adminIndexRoute,
      adminCollectionsRoute,
      adminCollectionRoute,
      adminDraftsRoute,
      adminDraftRoute,
      adminUsersRoute,
      adminModulesRoute,
      adminAuditRoute,
      adminSettingsRoute,
    ]),
  ]),
])

export const router = createRouter({ routeTree, defaultPreload: 'intent' })

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router
  }
}
