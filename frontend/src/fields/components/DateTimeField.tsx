import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

function dateTimeInputValue(value: unknown): string {
  if (typeof value !== 'string' || value === '') {
    return ''
  }
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) {
    return value.slice(0, 16)
  }
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return local.toISOString().slice(0, 16)
}

export function DateTimeField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      type="datetime-local"
      disabled={disabled}
      value={dateTimeInputValue(value)}
      onChange={(event) => onChange(event.target.value === '' ? null : event.target.value)}
    />
  )
}
