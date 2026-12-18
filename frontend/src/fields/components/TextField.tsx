import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import type { FieldInputProps } from '../types'

export function TextField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const multiline = field.config.multiline === true || field.ui_schema?.widget === 'textarea'
  const maxLength =
    typeof field.config.max_length === 'number' ? field.config.max_length : undefined
  const common = {
    id,
    disabled,
    value: value === null || value === undefined ? '' : String(value),
    onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      onChange(event.target.value),
    maxLength,
  }
  return multiline ? <Textarea {...common} rows={3} /> : <Input {...common} />
}
