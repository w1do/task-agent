import { useMemo } from 'react'
import { createColumnHelper, tableFeatures } from '@tanstack/react-table'

import type { RecordItem } from '@/api'
import { FieldValue } from '@/components/records/FieldValue'
import { Button } from '@/components/ui/button'
import type { UiStrings } from '@/i18n'
import type { Locale } from '@/i18n/locale'
import { formatDateTime } from '@/lib/format'
import type { TableField } from './sectionQuery'

export const features = tableFeatures({})
const columnHelper = createColumnHelper<typeof features, RecordItem>()
export function useRecordColumns({
  tableFields,
  canWrite,
  onEdit,
  onDelete,
  t,
  locale,
}: {
  tableFields: TableField[]
  canWrite: boolean
  onEdit: (record: RecordItem) => void
  onDelete: (record: RecordItem) => void
  t: UiStrings
  locale: Locale
}) {
  return useMemo(
    () =>
      columnHelper.columns([
        columnHelper.accessor((row) => row.id, {
          id: 'id',
          header: t.section.idColumn,
          cell: (info) => <span className="font-mono text-xs">{String(info.getValue())}</span>,
        }),
        ...tableFields.map(({ field, label }) =>
          columnHelper.accessor((row) => row.data[field.key], {
            id: `field:${field.key}`,
            header: label,
            cell: (info) => (
              <FieldValue
                field={field}
                value={info.getValue()}
                expanded={info.row.original.expanded?.[field.key]}
              />
            ),
          }),
        ),
        columnHelper.accessor((row) => row.updated_at, {
          id: 'updated_at',
          header: t.section.updatedAt,
          cell: (info) => (
            <span className="whitespace-nowrap text-xs text-muted-foreground">
              {formatDateTime(info.getValue(), locale)}
            </span>
          ),
        }),
        ...(canWrite
          ? [
              columnHelper.display({
                id: 'actions',
                header: t.common.actions,
                cell: ({ row }) => (
                  <div className="flex justify-end gap-1">
                    <Button variant="ghost" size="sm" onClick={() => onEdit(row.original)}>
                      {t.common.edit}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-destructive"
                      onClick={() => onDelete(row.original)}
                    >
                      {t.common.delete}
                    </Button>
                  </div>
                ),
              }),
            ]
          : []),
      ]),
    [tableFields, canWrite, onEdit, onDelete, t, locale],
  )

}
