import type { Field, RecordItem } from '@/api'
import { useT } from '@/i18n'
import { recordTitle } from './viewConfig'

export interface KanbanCardProps {
  record: RecordItem
  fields: Field[]
  canWrite: boolean
  onEdit: () => void
  onMove: (direction: -1 | 1) => void
}

export function KanbanCard({ record, fields, canWrite, onEdit, onMove }: KanbanCardProps) {
  const t = useT()
  const title = recordTitle(record, fields)
  const titleField = fields.find((field) => {
    const value = record.data[field.key]
    return (
      (typeof value === 'string' && value.trim().length > 0) ||
      typeof value === 'number'
    )
  })
  const secondary = fields
    .filter(
      (field) =>
        field.key !== titleField?.key &&
        record.data[field.key] !== null &&
        record.data[field.key] !== undefined &&
        record.data[field.key] !== '',
    )
    .slice(0, 2)
  return (
    <article
      draggable={canWrite}
      tabIndex={0}
      aria-label={`${title}: ${t.views.moveHint}`}
      className="m-1 cursor-pointer rounded-md border border-border bg-card p-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      onClick={onEdit}
      onKeyDown={(event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onEdit()
          return
        }
        if (!canWrite) {
          return
        }
        if (event.key === 'ArrowLeft') {
          event.preventDefault()
          onMove(-1)
        }
        if (event.key === 'ArrowRight') {
          event.preventDefault()
          onMove(1)
        }
      }}
      onDragStart={(event) => {
        event.dataTransfer.setData('text/plain', String(record.id))
        event.dataTransfer.effectAllowed = 'move'
      }}
    >
      <p className="font-medium">{title}</p>
      {secondary.length > 0 ? (
        <p className="truncate text-xs text-muted-foreground">
          {secondary
            .map((field) => {
              const value = record.data[field.key]
              return `${field.label}: ${value === null || value === undefined ? t.common.none : String(value)}`
            })
            .join(' · ')}
        </p>
      ) : null}
    </article>
  )
}
