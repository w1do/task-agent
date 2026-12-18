import { useState } from 'react'

import type { Field, ViewConfig } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import { ColumnPicker } from './ColumnPicker'
import { FilterBuilder } from './FilterBuilder'
import { ViewPlacementFields } from './ViewPlacementFields'
import { ViewSortFields } from './ViewSortFields'
import {
  formatFilter,
  formatSort,
  parseFilter,
  parseSort,
  type FilterCondition,
  type ViewKind,
} from './viewConfig'

export interface ViewEditorInitial {
  name?: string
  kind: ViewKind
  filters: string[]
  sort: string
  columns: string[]
  groupBy: string
  dateField: string
  cardFields: string[]
  shared?: boolean
  isDefault?: boolean
}

export interface ViewEditorPayload {
  name: string
  kind: ViewKind
  config: ViewConfig
  shared: boolean
  is_default: boolean
}

export interface ViewEditorDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  fields: Field[]
  initial: ViewEditorInitial
  mode: 'create' | 'edit'
  pending?: boolean
  error?: unknown
  onSubmit: (payload: ViewEditorPayload) => void
}

function parseFilters(filters: string[]): FilterCondition[] {
  return filters.flatMap((item) => {
    const parsed = parseFilter(item)
    return parsed ? [parsed] : []
  })
}

export function ViewEditorDialog({
  open,
  onOpenChange,
  fields,
  initial,
  mode,
  pending = false,
  error,
  onSubmit,
}: ViewEditorDialogProps) {
  const t = useT()
  const [name, setName] = useState(initial.name ?? '')
  const [kind, setKind] = useState<ViewKind>(initial.kind)
  const [filters, setFilters] = useState<FilterCondition[]>(() => parseFilters(initial.filters))
  const [sortKey, setSortKey] = useState(() => parseSort(initial.sort).key)
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>(() => parseSort(initial.sort).dir)
  const [columns, setColumns] = useState<string[]>(initial.columns)
  const [groupBy, setGroupBy] = useState(initial.groupBy)
  const [dateField, setDateField] = useState(initial.dateField)
  const [cardFields, setCardFields] = useState<string[]>(initial.cardFields)
  const [shared, setShared] = useState(initial.shared === true)
  const [isDefault, setIsDefault] = useState(initial.isDefault === true)


  const submit = () => {
    const config: ViewConfig = {
      filters: filters.filter((item) => item.key && item.value !== '').map(formatFilter),
      sort: formatSort(sortKey, sortDir),
      columns,
      card_fields: cardFields,
    }
    if (groupBy) {
      config.group_by = groupBy
    }
    if (dateField) {
      config.date_field = dateField
    }
    onSubmit({
      name: name.trim(),
      kind,
      config,
      shared,
      is_default: isDefault,
    })
  }


  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title={mode === 'create' ? t.views.editorTitleCreate : t.views.editorTitleEdit}
      footer={
        <>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={pending}>
            {t.common.cancel}
          </Button>
          <Button onClick={submit} disabled={pending || name.trim() === ''}>
            {pending
              ? t.common.saving
              : mode === 'create'
                ? t.views.submitCreate
                : t.views.submitSave}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <div className="grid gap-1.5">
          <Label htmlFor="view-name">{t.views.nameLabel}</Label>
          <Input
            id="view-name"
            required
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="view-kind">{t.views.kindLabel}</Label>
          <Select
            id="view-kind"
            value={kind}
            onChange={(event) => setKind(event.target.value as ViewKind)}
          >
            {(['table', 'kanban', 'calendar', 'cards'] as const).map((item) => (
              <option key={item} value={item}>
                {t.views.kinds[item]}
              </option>
            ))}
          </Select>
        </div>
        <FilterBuilder fields={fields} filters={filters} onChange={setFilters} />
        <ViewSortFields
          fields={fields}
          sortKey={sortKey}
          sortDir={sortDir}
          onSortKeyChange={setSortKey}
          onSortDirChange={setSortDir}
        />
        <ColumnPicker fields={fields} columns={columns} onChange={setColumns} />
        <ViewPlacementFields
          fields={fields}
          groupBy={groupBy}
          dateField={dateField}
          cardFields={cardFields}
          shared={shared}
          isDefault={isDefault}
          onGroupByChange={setGroupBy}
          onDateFieldChange={setDateField}
          onCardFieldsChange={setCardFields}
          onSharedChange={setShared}
          onIsDefaultChange={setIsDefault}
        />
        {error ? <ErrorAlert error={error} title={t.views.saveError} /> : null}
      </div>
    </Dialog>
  )
}
