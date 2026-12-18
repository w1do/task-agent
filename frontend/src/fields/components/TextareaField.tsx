import { Textarea } from '@/components/ui/textarea'
import type { FieldInputProps } from '../types'

export function TextareaField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const maxLength =
    typeof field.config.max_length === 'number' ? field.config.max_length : undefined
  return (
    <Textarea
      id={id}
      rows={3}
      maxLength={maxLength}
      disabled={disabled}
      value={value === null || value === undefined ? '' : String(value)}
      onChange={(event) => onChange(event.target.value)}
    />
  )
}
