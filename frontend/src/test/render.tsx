import type { ReactElement } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import {
  RouterProvider,
  createMemoryHistory,
  createRootRoute,
  createRoute,
  createRouter,
} from '@tanstack/react-router'
import { render } from '@testing-library/react'

/** Renders a component inside a memory router (with a `/c/$slug` route) and a QueryClient. */
export async function renderWithRouter(ui: ReactElement, initialPath = '/') {
  const rootRoute = createRootRoute({ component: () => <>{ui}</> })
  const indexRoute = createRoute({ getParentRoute: () => rootRoute, path: '/' })
  const sectionRoute = createRoute({ getParentRoute: () => rootRoute, path: '/c/$slug' })
  const router = createRouter({
    routeTree: rootRoute.addChildren([indexRoute, sectionRoute]),
    history: createMemoryHistory({ initialEntries: [initialPath] }),
  })
  await router.load()
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
}
