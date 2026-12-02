import { Select } from '@/components/ui/select'
import type { FieldInputProps } from '../types'

interface StatusOption {
  value: string
  label?: string
  color?: string
}

function readOptions(field: FieldInputProps['field']): StatusOption[] {
  const raw = field.config.options
  if (!Array.isArray(raw)) {
    return []
  }
  return raw.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const option = item as Record<string, unknown>
    if (typeof option.value !== 'string') return []
    return [
      {
        value: option.value,
        label: typeof option.label === 'string' ? option.label : undefined,
        color: typeof option.color === 'string' ? option.color : undefined,
      },
    ]
  })
}

export function StatusSelect({ field, value, onChange, disabled, id }: FieldInputProps) {
  const options = readOptions(field)
  return (
    <Select
      id={id}
      disabled={disabled || options.length === 0}
      value={typeof value === 'string' ? value : ''}
      onChange={(event) => onChange(event.target.value === '' ? '' : event.target.value)}
    >
      <option value="">— не выбрано —</option>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label ?? option.value}
        </option>
      ))}
    </Select>
  )
}
