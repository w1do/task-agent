import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

function readonlyText(value: unknown): string {
  if (value === null || value === undefined) {
    return ''
  }
  if (typeof value === 'object') {
    return JSON.stringify(value)
  }
  return String(value)
}

export function ReadonlyField({ value, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      readOnly
      disabled={disabled}
      value={readonlyText(value)}
      className="text-muted-foreground"
    />
  )
}
