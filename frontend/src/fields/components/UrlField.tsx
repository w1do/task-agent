import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

export function UrlField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      type="url"
      inputMode="url"
      disabled={disabled}
      value={value === null || value === undefined ? '' : String(value)}
      onChange={(event) => onChange(event.target.value)}
    />
  )
}
