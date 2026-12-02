import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

export function PhoneField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      type="tel"
      placeholder="+7 900 000-00-00"
      disabled={disabled}
      value={value === null || value === undefined ? '' : String(value)}
      onChange={(event) => onChange(event.target.value)}
    />
  )
}
