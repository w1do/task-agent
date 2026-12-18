import { Link } from '@tanstack/react-router'

import type { MenuNode } from '@/api'
import { useI18n } from '@/i18n'
import { cn } from '@/lib/utils'

const buttonClass =
  'group relative flex h-9 w-9 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'
const activeClass =
  'bg-primary/15 text-primary hover:bg-primary/20 hover:text-primary'

const ICONS = {
  home: 'M3 10.5 12 3l9 7.5V21H3z',
  collection: 'M4 5h16v14H4zM8 9h8M8 13h5',
  section: 'M5 5h14v14H5zM9 9h6v6H9z',
  users:
    'M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm13 10v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75',
  drafts: 'M5 4h14v16H5zM9 8h6M9 12h6M9 16h4',
  modules: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  audit: 'M12 3a9 9 0 1 0 9 9M12 7v5l3 2',
  settings:
    'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09a1.7 1.7 0 0 0-1.11-1.55 1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.7 1.7 0 0 0 .34-1.87 1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09a1.7 1.7 0 0 0 1.55-1.11 1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.7 1.7 0 0 0 1.87.34H9a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.7 1.7 0 0 0-.34 1.87V9a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1z',
} as const

function NavIcon({ name }: { name: string }) {
  const path = ICONS[name as keyof typeof ICONS] ?? ICONS.section
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4"
    >
      <path d={path} />
    </svg>
  )
}

function nodeIcon(node: MenuNode): string {
  if (node.icon && node.icon in ICONS) {
    return node.icon
  }
  return node.collection_slug ? 'collection' : 'section'
}

function MenuBranch({ nodes, depth = 0 }: { nodes: MenuNode[]; depth?: number }) {
  return (
    <ul className={cn('flex flex-col items-center gap-1', depth > 0 && 'pl-1')}>
      {nodes.map((node) => (
        <li key={node.id} className="flex flex-col items-center">
          {node.collection_slug ? (
            <Link
              to="/c/$slug"
              params={{ slug: node.collection_slug }}
              className={buttonClass}
              activeProps={{ className: cn(buttonClass, activeClass) }}
              title={node.label}
            >
              <NavIcon name={nodeIcon(node)} />
              <span className="sr-only">{node.label}</span>
            </Link>
          ) : (
            <span
              className="flex h-8 w-9 items-center justify-center text-muted-foreground"
              title={node.label}
            >
              <NavIcon name={nodeIcon(node)} />
              <span className="sr-only">{node.label}</span>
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

export function SidebarNav({ menu, isSuperadmin = false, loading = false }: SidebarNavProps) {
  const { t, toggleLocale } = useI18n()
  const adminLinks = [
    { to: '/admin/collections', label: t.nav.collections, icon: 'collection' },
    { to: '/admin/drafts', label: t.nav.drafts, icon: 'drafts' },
    { to: '/admin/users', label: t.nav.users, icon: 'users' },
    { to: '/admin/modules', label: t.nav.modules, icon: 'modules' },
    { to: '/admin/audit', label: t.nav.audit, icon: 'audit' },
    { to: '/admin/settings', label: t.nav.settings, icon: 'settings' },
  ] as const
  return (
    <nav
      aria-label={t.a11y.sidebarLandmark}
      className="flex h-full w-14 flex-col items-center gap-4 overflow-y-auto p-2"
    >
      <Link to="/" className={buttonClass} title={t.app.brand}>
        <NavIcon name="home" />
        <span className="sr-only">{t.app.brand}</span>
      </Link>
      <div className="flex flex-col items-center gap-1">
        {loading ? (
          <p className="sr-only">{t.nav.loading}</p>
        ) : menu.length === 0 ? (
          <p className="sr-only">{t.nav.empty}</p>
        ) : (
          <MenuBranch nodes={menu} />
        )}
      </div>
      <div className="mt-auto flex flex-col items-center gap-1 border-t border-border pt-3">
        {isSuperadmin ? (
          <>
            <span className="sr-only">{t.nav.admin}</span>
            {adminLinks.map((item) => (
              <Link
                key={item.to}
                to={item.to}
                className={buttonClass}
                activeProps={{ className: cn(buttonClass, activeClass) }}
                title={item.label}
              >
                <NavIcon name={item.icon} />
                <span className="sr-only">{item.label}</span>
              </Link>
            ))}
          </>
        ) : null}
        <button
          type="button"
          className={buttonClass}
          aria-label={t.app.switchLanguage}
          title={t.app.language}
          onClick={toggleLocale}
        >
          <span className="text-[11px] font-semibold" aria-hidden="true">
            {t.app.switchLanguageShort}
          </span>
        </button>
      </div>
    </nav>
  )
}
