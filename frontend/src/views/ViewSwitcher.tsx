import { useT } from '@/i18n'
import { VIEW_KINDS, type ViewKind } from './viewConfig'

export interface ViewSwitcherProps {
  kind: ViewKind
  onChange: (kind: ViewKind) => void
}

export function ViewSwitcher({ kind, onChange }: ViewSwitcherProps) {
  const t = useT()
  return (
    <div role="group" aria-label={t.views.switcherLabel} className="flex flex-wrap gap-1">
      {VIEW_KINDS.map((item) => (
        <button
          key={item}
          type="button"
          aria-pressed={item === kind}
          className={
            item === kind
              ? 'rounded-md border border-primary/40 bg-primary/15 px-3 py-1 text-sm font-medium text-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'
              : 'rounded-md border border-border bg-background px-3 py-1 text-sm text-muted-foreground hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring'
          }
          onClick={() => onChange(item)}
        >
          {t.views.kinds[item]}
        </button>
      ))}
    </div>
  )
}
