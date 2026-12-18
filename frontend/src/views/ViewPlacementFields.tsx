import type { Field } from '@/api'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import { dateableFields, groupableFields } from './viewConfig'

export interface ViewPlacementFieldsProps {
  fields: Field[]
  groupBy: string
  dateField: string
  cardFields: string[]
  shared: boolean
  isDefault: boolean
  onGroupByChange: (value: string) => void
  onDateFieldChange: (value: string) => void
  onCardFieldsChange: (value: string[]) => void
  onSharedChange: (value: boolean) => void
  onIsDefaultChange: (value: boolean) => void
}

export function ViewPlacementFields({
  fields,
  groupBy,
  dateField,
  cardFields,
  shared,
  isDefault,
  onGroupByChange,
  onDateFieldChange,
  onCardFieldsChange,
  onSharedChange,
  onIsDefaultChange,
}: ViewPlacementFieldsProps) {
  const t = useT()
  const groups = groupableFields(fields)
  const dates = dateableFields(fields)
  const toggleCardField = (key: string, checked: boolean) => {
    const next = checked
      ? [...cardFields, key]
      : cardFields.filter((item) => item !== key)
    onCardFieldsChange(fields.map((field) => field.key).filter((item) => next.includes(item)))
  }
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="grid gap-1.5">
          <Label htmlFor="view-group">{t.views.groupByLabel}</Label>
          <Select id="view-group" value={groupBy} onChange={(event) => onGroupByChange(event.target.value)}>
            <option value="">{t.views.notSelected}</option>
            {groups.map((field) => (
              <option key={field.key} value={field.key}>
                {field.label}
              </option>
            ))}
          </Select>
        </div>
        <div className="grid gap-1.5">
          <Label htmlFor="view-date">{t.views.dateFieldLabel}</Label>
          <Select id="view-date" value={dateField} onChange={(event) => onDateFieldChange(event.target.value)}>
            <option value="">{t.views.notSelected}</option>
            {dates.map((field) => (
              <option key={field.key} value={field.key}>
                {field.label}
              </option>
            ))}
          </Select>
        </div>
      </div>
      <fieldset className="grid gap-2">
        <legend className="text-sm font-medium">{t.views.cardFieldsLabel}</legend>
        <div className="flex flex-wrap gap-3">
          {fields.map((field) => (
            <label key={field.key} className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={cardFields.includes(field.key)}
                onChange={(event) => toggleCardField(field.key, event.target.checked)}
              />
              {field.label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="flex flex-wrap gap-4">
        <label className="flex items-center gap-2 text-sm">
          <Checkbox checked={shared} onChange={(event) => onSharedChange(event.target.checked)} />
          {t.views.shared}
        </label>
        <label className="flex items-center gap-2 text-sm">
          <Checkbox
            checked={isDefault}
            onChange={(event) => onIsDefaultChange(event.target.checked)}
          />
          {t.views.isDefault}
        </label>
      </div>
    </>
  )
}
