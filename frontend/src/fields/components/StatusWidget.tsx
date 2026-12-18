import { Badge } from '@/components/ui/badge'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import { fieldOptions, optionByValue } from '../options'
import { statusColorClass } from '../status'
import type { FieldInputProps } from '../types'

export function StatusWidget({ field, value, onChange, disabled, id }: FieldInputProps) {
  const t = useT()
  const options = fieldOptions(field)
  const current = value === null || value === undefined ? '' : String(value)
  const selected = optionByValue(options, current)
  return (
    <div className="flex items-center gap-2">
      <Select
        id={id}
        disabled={disabled || options.length === 0}
        value={current}
        onChange={(event) => onChange(event.target.value === '' ? null : event.target.value)}
        className="flex-1"
      >
        <option value="">{t.common.none}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </Select>
      {current ? (
        <Badge variant="outline" className={statusColorClass(selected?.color)}>
          {selected?.label ?? current}
        </Badge>
      ) : null}
    </div>
  )
}
