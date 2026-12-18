import type { FieldInputProps } from '../types'
import { RefInput } from './RefInput'

export function RefField({ field, value, onChange, disabled, id }: FieldInputProps) {
  return (
    <RefInput
      field={field}
      value={value}
      onChange={onChange}
      disabled={disabled}
      id={id}
      multiple={false}
    />
  )
}
