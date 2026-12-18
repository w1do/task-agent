import type { BoardColumn, Field, RecordItem } from '@/api'
import { VirtualList } from '@/components/VirtualList'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { statusColorClass } from '@/fields/status'
import { useT } from '@/i18n'
import { KanbanCard } from './KanbanCard'

export interface KanbanColumnProps {
  column: BoardColumn
  items: RecordItem[]
  fields: Field[]
  canWrite: boolean
  nextCursor: string | null
  loadingMore: boolean
  onLoadMore: () => void
  onDragOver: (event: React.DragEvent<HTMLDivElement>) => void
  onDrop: (event: React.DragEvent<HTMLDivElement>) => void
  onEdit: (record: RecordItem) => void
  onMove: (record: RecordItem, direction: -1 | 1) => void
}

export function KanbanColumn({
  column,
  items,
  fields,
  canWrite,
  nextCursor,
  loadingMore,
  onLoadMore,
  onDragOver,
  onDrop,
  onEdit,
  onMove,
}: KanbanColumnProps) {
  const t = useT()
  const label = column.label ?? (column.value === null ? t.views.noGroupValue : String(column.value))
  return (
    <section
      aria-label={label}
      className="flex w-72 shrink-0 flex-col rounded-lg border border-border bg-background/40"
      onDragOver={onDragOver}
      onDrop={onDrop}
    >
      <header className="flex items-center justify-between gap-2 border-b border-border px-3 py-2">
        <div className="flex items-center gap-2">
          <h2 className="text-sm font-medium">{label}</h2>
          {column.color ? (
            <Badge variant="outline" className={statusColorClass(column.color)}>
              {column.count}
            </Badge>
          ) : (
            <Badge variant="secondary">{column.count}</Badge>
          )}
        </div>
      </header>
      <div className="min-h-[80px] flex-1">
        {items.length === 0 ? (
          <p className="p-3 text-xs text-muted-foreground">{t.views.columnEmpty}</p>
        ) : (
          <VirtualList
            items={items}
            estimateSize={64}
            className="max-h-[480px]"
            getKey={(item) => item.id}
            ariaLabel={label}
            renderItem={(record) => (
              <KanbanCard
                record={record}
                fields={fields}
                canWrite={canWrite}
                onEdit={() => onEdit(record)}
                onMove={(direction) => onMove(record, direction)}
              />
            )}
          />
        )}
      </div>
      {nextCursor ? (
        <Button
          variant="ghost"
          size="sm"
          className="m-2"
          disabled={loadingMore}
          onClick={onLoadMore}
        >
          {loadingMore ? t.views.loadingMore : t.views.moreInColumn}
        </Button>
      ) : null}
    </section>
  )
}
