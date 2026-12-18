import type { Field } from '@/api'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Label } from '@/components/ui/label'
import { useT } from '@/i18n'

export interface ColumnPickerProps {
  fields: Field[]
  columns: string[]
  onChange: (columns: string[]) => void
}

function effectiveColumns(fields: Field[], columns: string[]): string[] {
  const known = new Set(fields.map((field) => field.key))
  if (columns.length === 0) {
    return fields.map((field) => field.key)
  }
  return columns.filter((key) => known.has(key))
}

export function ColumnPicker({ fields, columns, onChange }: ColumnPickerProps) {
  const t = useT()
  const selected = effectiveColumns(fields, columns)
  const toggle = (key: string, checked: boolean) => {
    const next = checked ? [...selected, key] : selected.filter((item) => item !== key)
    onChange(next)
  }
  const move = (index: number, delta: number) => {
    const nextIndex = index + delta
    if (nextIndex < 0 || nextIndex >= selected.length) {
      return
    }
    const next = [...selected]
    const [item] = next.splice(index, 1)
    next.splice(nextIndex, 0, item)
    onChange(next)
  }
  return (
    <fieldset className="grid gap-2">
      <legend className="text-sm font-medium">{t.views.columnsLabel}</legend>
      <p className="text-xs text-muted-foreground">{t.views.columnsHint}</p>
      <ul className="grid gap-1">
        {fields.map((field) => {
          const index = selected.indexOf(field.key)
          const checked = index >= 0
          return (
            <li key={field.key} className="flex items-center gap-2 text-sm">
              <Checkbox
                id={`view-column-${field.key}`}
                checked={checked}
                onChange={(event) => toggle(field.key, event.target.checked)}
              />
              <Label htmlFor={`view-column-${field.key}`} className="flex-1 font-normal">
                {field.label}
              </Label>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`${t.common.back} ${field.label}`}
                disabled={!checked || index <= 0}
                onClick={() => move(index, -1)}
              >
                ↑
              </Button>
              <Button
                variant="ghost"
                size="sm"
                aria-label={`${t.common.next} ${field.label}`}
                disabled={!checked || index < 0 || index >= selected.length - 1}
                onClick={() => move(index, 1)}
              >
                ↓
              </Button>
            </li>
          )
        })}
      </ul>
    </fieldset>
  )
}
