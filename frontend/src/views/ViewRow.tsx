import type { View } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useT } from '@/i18n'

export interface ViewRowProps {
  view: View
  active: boolean
  pending?: boolean
  onApply: () => void
  onEdit: () => void
  onRename: () => void
  onToggleShared: () => void
  onMakeDefault: () => void
  onDelete: () => void
}

export function ViewRow({
  view,
  active,
  pending = false,
  onApply,
  onEdit,
  onRename,
  onToggleShared,
  onMakeDefault,
  onDelete,
}: ViewRowProps) {
  const t = useT()
  return (
    <li className="flex flex-wrap items-center gap-2 rounded-md border border-border bg-background/40 p-2">
      <Button
        variant={active ? 'default' : 'outline'}
        size="sm"
        aria-pressed={active}
        aria-label={`${t.views.apply}: ${view.name}`}
        onClick={onApply}
      >
        {view.name}
      </Button>
      {view.is_default ? <Badge variant="secondary">{t.views.isDefault}</Badge> : null}
      {view.shared ? <Badge variant="outline">{t.views.shared}</Badge> : null}
      <div className="ml-auto flex flex-wrap items-center gap-1">
        <Button variant="ghost" size="sm" onClick={onEdit} disabled={pending}>
          {t.common.edit}
        </Button>
        <Button variant="ghost" size="sm" onClick={onRename} disabled={pending}>
          {t.views.rename}
        </Button>
        <Button variant="ghost" size="sm" onClick={onToggleShared} disabled={pending}>
          {view.shared ? t.views.own : t.views.shared}
        </Button>
        <Button variant="ghost" size="sm" onClick={onMakeDefault} disabled={pending}>
          {t.views.makeDefault}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          className="text-destructive"
          onClick={onDelete}
          disabled={pending}
        >
          {t.common.delete}
        </Button>
      </div>
    </li>
  )
}
