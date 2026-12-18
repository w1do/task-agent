import { Checkbox } from '@/components/ui/checkbox'
import type { FieldInputProps } from '../types'

export function CheckboxField({ value, onChange, disabled, id }: FieldInputProps) {
  return (
    <Checkbox
      id={id}
      disabled={disabled}
      checked={value === true}
      onChange={(event) => onChange(event.target.checked)}
    />
  )
}
