import { Select } from '@/components/ui/select'
import { ru } from '@/i18n/ru'
import { fieldOptions } from '../options'
import type { FieldInputProps } from '../types'

export function StatusSelect({ field, value, onChange, disabled, id }: FieldInputProps) {
  const options = fieldOptions(field)
  return (
    <Select
      id={id}
      disabled={disabled || options.length === 0}
      value={typeof value === 'string' ? value : ''}
      onChange={(event) => onChange(event.target.value === '' ? '' : event.target.value)}
    >
      <option value="">{ru.common.none}</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  )
}
