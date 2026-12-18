import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

function dateInputValue(value: unknown): string {
  if (typeof value !== 'string') {
    return ''
  }
  const match = value.match(/^\d{4}-\d{2}-\d{2}/)
  return match ? match[0] : ''
}

export function DateField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      type="date"
      disabled={disabled}
      value={dateInputValue(value)}
      onChange={(event) => onChange(event.target.value === '' ? null : event.target.value)}
    />
  )
}
