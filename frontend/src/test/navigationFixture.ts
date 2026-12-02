import type { MenuNode } from '@/api'

export const MOCK_MENU: MenuNode[] = [
  {
    id: 1,
    label: 'Сделки',
    icon: null,
    order: 0,
    collection_slug: 'deals',
    can_read: true,
    can_write: true,
    children: [],
  },
  {
    id: 2,
    label: 'Справочники',
    icon: null,
    order: 1,
    collection_slug: null,
    can_read: true,
    can_write: false,
    children: [
      {
        id: 3,
        label: 'Клиенты',
        icon: null,
        order: 0,
        collection_slug: 'clients',
        can_read: true,
        can_write: false,
        children: [],
      },
    ],
  },
]
