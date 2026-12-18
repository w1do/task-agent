import type { Field, RecordItem } from '@/api'
import { FieldValue } from '@/components/records/FieldValue'

export interface RecordCardProps {
  record: RecordItem
  fields: Field[]
  fieldKeys: string[]
  titleField?: Field
}

export function RecordCard({ record, fields, fieldKeys, titleField }: RecordCardProps) {
  const selected = fieldKeys
    .map((key) => fields.find((field) => field.key === key))
    .filter((field): field is Field => Boolean(field))
  const titleSource = titleField ?? selected[0] ?? fields[0]
  const titleValue = titleSource ? record.data[titleSource.key] : undefined
  const title =
    titleValue !== null && titleValue !== undefined && titleValue !== ''
      ? String(titleValue)
      : `#${record.id}`
  return (
    <div className="space-y-1 p-2">
      <p className="truncate text-sm font-medium">{title}</p>
      {selected
        .filter((field) => field.key !== titleSource?.key)
        .map((field) => (
          <div key={field.key} className="flex items-baseline justify-between gap-2 text-xs">
            <span className="text-muted-foreground">{field.label}</span>
            <span className="truncate text-right">
              <FieldValue
                field={field}
                value={record.data[field.key]}
                expanded={record.expanded?.[field.key]}
              />
            </span>
          </div>
        ))}
    </div>
  )
}
