import { Link } from '@tanstack/react-router'

import type { MenuNode } from '@/api'
import { cn } from '@/lib/utils'

const linkClass = 'block rounded-md px-3 py-1.5 text-sm text-slate-700 hover:bg-slate-100'
const activeClass = 'bg-slate-900 text-white hover:bg-slate-900'

const ADMIN_LINKS = [
  { to: '/admin/collections', label: 'Коллекции' },
  { to: '/admin/drafts', label: 'Черновики' },
  { to: '/admin/users', label: 'Пользователи' },
  { to: '/admin/modules', label: 'Модули полей' },
  { to: '/admin/audit', label: 'Аудит' },
  { to: '/admin/settings', label: 'Настройки' },
] as const

function MenuBranch({ nodes, depth = 0 }: { nodes: MenuNode[]; depth?: number }) {
  return (
    <ul className={cn('space-y-0.5', depth > 0 && 'ml-3 border-l pl-2')}>
      {nodes.map((node) => (
        <li key={node.id}>
          {node.collection_slug ? (
            <Link
              to="/c/$slug"
              params={{ slug: node.collection_slug }}
              className={linkClass}
              activeProps={{ className: cn(linkClass, activeClass) }}
            >
              {node.label}
            </Link>
          ) : (
            <span className="block px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">
              {node.label}
            </span>
          )}
          {node.children.length > 0 ? <MenuBranch nodes={node.children} depth={depth + 1} /> : null}
        </li>
      ))}
    </ul>
  )
}

export interface SidebarNavProps {
  menu: MenuNode[]
  isSuperadmin?: boolean
  loading?: boolean
}

/** Left navigation rendered solely from `GET /api/navigation`. */
export function SidebarNav({ menu, isSuperadmin = false, loading = false }: SidebarNavProps) {
  return (
    <nav aria-label="Разделы" className="flex h-full flex-col gap-6 overflow-y-auto p-4">
      <Link to="/" className="px-3 text-lg font-semibold tracking-tight">
        CRM
      </Link>
      <div>
        <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Разделы
        </p>
        {loading ? (
          <p className="px-3 text-sm text-muted-foreground">Загрузка меню…</p>
        ) : menu.length === 0 ? (
          <p className="px-3 text-sm text-muted-foreground">Разделов пока нет</p>
        ) : (
          <MenuBranch nodes={menu} />
        )}
      </div>
      {isSuperadmin ? (
        <div>
          <p className="px-3 pb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Администрирование
          </p>
          <ul className="space-y-0.5">
            {ADMIN_LINKS.map((item) => (
              <li key={item.to}>
                <Link
                  to={item.to}
                  className={linkClass}
                  activeProps={{ className: cn(linkClass, activeClass) }}
                >
                  {item.label}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </nav>
  )
}
