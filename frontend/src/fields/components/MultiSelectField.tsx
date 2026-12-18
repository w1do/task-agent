import { Select } from '@/components/ui/select'
import { fieldOptions } from '../options'
import type { FieldInputProps } from '../types'

export function MultiSelectField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const options = fieldOptions(field)
  const selected = Array.isArray(value) ? value.map((item) => String(item)) : []
  return (
    <Select
      id={id}
      multiple
      size={Math.min(Math.max(options.length, 2), 6)}
      disabled={disabled || options.length === 0}
      value={selected}
      onChange={(event) => {
        const next = Array.from(event.target.selectedOptions).map((option) => option.value)
        onChange(next.length === 0 ? null : next)
      }}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </Select>
  )
}
