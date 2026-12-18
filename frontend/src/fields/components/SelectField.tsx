import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import { fieldOptions } from '../options'
import type { FieldInputProps } from '../types'

export function SelectField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const t = useT()
  const options = fieldOptions(field)
  const current = value === null || value === undefined ? '' : String(value)
  return (
    <Select
      id={id}
      disabled={disabled || options.length === 0}
      value={current}
      onChange={(event) => onChange(event.target.value === '' ? null : event.target.value)}
    >
      <option value="">{t.common.none}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  )
}
