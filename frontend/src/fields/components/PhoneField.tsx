import { Input } from '@/components/ui/input'
import { ru } from '@/i18n/ru'
import type { FieldInputProps } from '../types'

export function PhoneField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Input
      id={id}
      type="tel"
      placeholder={ru.fields.phonePlaceholder}
      disabled={disabled}
      value={value === null || value === undefined ? '' : String(value)}
      onChange={(event) => onChange(event.target.value)}
    />
  )
}
