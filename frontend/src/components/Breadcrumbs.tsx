import { Link } from '@tanstack/react-router'

import type { Breadcrumb } from '@/api'
import { useT } from '@/i18n'

export function Breadcrumbs({ items }: { items: Breadcrumb[] }) {
  const t = useT()
  if (items.length === 0) {
    return null
  }
  return (
    <nav aria-label={t.a11y.breadcrumbs}>
      <ol className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
        {items.map((item, index) => {
          const isLast = index === items.length - 1
          return (
            <li key={`${item.label}-${index}`} className="flex items-center gap-1">
              {index > 0 ? <span aria-hidden="true">/</span> : null}
              {item.collection_slug && !isLast ? (
                <Link
                  to="/c/$slug"
                  params={{ slug: item.collection_slug }}
                  className="hover:text-foreground hover:underline"
                >
                  {item.label}
                </Link>
              ) : item.collection_slug === null && !isLast ? (
                <Link to="/" className="hover:text-foreground hover:underline">
                  {item.label}
                </Link>
              ) : (
                <span aria-current={isLast ? 'page' : undefined} className={isLast ? 'text-foreground' : undefined}>
                  {item.label}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
