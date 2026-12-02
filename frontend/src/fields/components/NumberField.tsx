import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

export function NumberField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const integer = field.config.integer === true
  const min = typeof field.config.min === 'number' ? field.config.min : undefined
  const max = typeof field.config.max === 'number' ? field.config.max : undefined
  return (
    <Input
      id={id}
      type="number"
      inputMode={integer ? 'numeric' : 'decimal'}
      step={integer ? 1 : 'any'}
      min={min}
      max={max}
      disabled={disabled}
      value={value === null || value === undefined ? '' : String(value)}
      onChange={(event) => {
        onChange(event.target.value)
      }}
    />
  )
}
