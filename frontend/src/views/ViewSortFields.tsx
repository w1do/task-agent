import type { Field } from '@/api'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'

export interface ViewSortFieldsProps {
  fields: Field[]
  sortKey: string
  sortDir: 'asc' | 'desc'
  onSortKeyChange: (value: string) => void
  onSortDirChange: (value: 'asc' | 'desc') => void
}

export function ViewSortFields({
  fields,
  sortKey,
  sortDir,
  onSortKeyChange,
  onSortDirChange,
}: ViewSortFieldsProps) {
  const t = useT()
  return (
    <div className="flex flex-wrap items-end gap-2">
      <div className="grid gap-1">
        <Label htmlFor="view-sort-field">{t.views.sortField}</Label>
        <Select
          id="view-sort-field"
          value={sortKey}
          onChange={(event) => onSortKeyChange(event.target.value)}
          className="w-44"
        >
          <option value="">{t.views.sortNone}</option>
          {fields.map((field) => (
            <option key={field.key} value={field.key}>
              {field.label}
            </option>
          ))}
        </Select>
      </div>
      <div className="grid gap-1">
        <Label htmlFor="view-sort-dir">{t.views.sortLabel}</Label>
        <Select
          id="view-sort-dir"
          value={sortDir}
          disabled={!sortKey}
          onChange={(event) => onSortDirChange(event.target.value as 'asc' | 'desc')}
          className="w-40"
        >
          <option value="asc">{t.views.sortAsc}</option>
          <option value="desc">{t.views.sortDesc}</option>
        </Select>
      </div>
    </div>
  )
}
