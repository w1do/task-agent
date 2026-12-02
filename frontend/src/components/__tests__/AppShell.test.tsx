import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import { AppShell } from '@/components/layout/AppShell'
import { MOCK_MENU } from '@/test/navigationFixture'
import { renderWithRouter } from '@/test/render'

vi.mock('@/api/hooks', () => ({
  useNavigation: () => ({
    data: { menu: MOCK_MENU, sections: [], warnings: [] },
    isLoading: false,
  }),
}))

vi.mock('@/auth/AuthProvider', () => ({
  useAuth: () => ({
    token: 'test-token',
    actor: {
      actor_type: 'user',
      actor_id: 'admin@example.com',
      is_superadmin: true,
      user_id: 1,
      email: 'admin@example.com',
      display_name: null,
    },
    isLoading: false,
    isSuperadmin: true,
    login: vi.fn(),
    logout: vi.fn(),
  }),
}))

describe('AppShell', () => {
  it('builds the sidebar from GET /api/navigation data', async () => {
    await renderWithRouter(<AppShell />)

    expect(await screen.findByRole('link', { name: 'Сделки' })).toHaveAttribute(
      'href',
      '/c/deals',
    )
    expect(screen.getByRole('link', { name: 'Клиенты' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Черновики' })).toHaveAttribute(
      'href',
      '/admin/drafts',
    )
  })
})
