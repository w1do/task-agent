import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { SidebarNav } from '@/components/SidebarNav'
import { MOCK_MENU } from '@/test/navigationFixture'
import { renderWithRouter } from '@/test/render'

describe('SidebarNav', () => {
  it('renders menu items from the navigation payload', async () => {
    await renderWithRouter(<SidebarNav menu={MOCK_MENU} />)

    const deals = await screen.findByRole('link', { name: 'Сделки' })
    expect(deals).toHaveAttribute('href', '/c/deals')
    expect(screen.getByRole('link', { name: 'Клиенты' })).toHaveAttribute('href', '/c/clients')
    expect(screen.getByText('Справочники')).toBeInTheDocument()
  })

  it('shows admin links only for superadmin', async () => {
    const { unmount } = await renderWithRouter(<SidebarNav menu={MOCK_MENU} />)
    expect(screen.queryByRole('link', { name: 'Пользователи' })).not.toBeInTheDocument()
    unmount()

    await renderWithRouter(<SidebarNav menu={MOCK_MENU} isSuperadmin />)
    expect(await screen.findByRole('link', { name: 'Пользователи' })).toHaveAttribute(
      'href',
      '/admin/users',
    )
  })
})
