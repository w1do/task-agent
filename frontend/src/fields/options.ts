import type { Field } from '@/api'

export interface FieldOption {
  value: string
  label: string
  color?: string
}

function readOptionList(raw: unknown): FieldOption[] {
  if (!Array.isArray(raw)) {
    return []
  }
  return raw.flatMap((item) => {
    if (typeof item === 'string' || typeof item === 'number') {
      const value = String(item)
      return [{ value, label: value }]
    }
    if (!item || typeof item !== 'object') {
      return []
    }
    const record = item as Record<string, unknown>
    const rawValue = record.value
    if (typeof rawValue !== 'string' && typeof rawValue !== 'number') {
      return []
    }
    const value = String(rawValue)
    return [
      {
        value,
        label: typeof record.label === 'string' ? record.label : value,
        color: typeof record.color === 'string' ? record.color : undefined,
      },
    ]
  })
}

export function fieldOptions(field: Field): FieldOption[] {
  const props = field.ui_schema?.props
  if (props && 'options' in props) {
    const fromSchema = readOptionList(props.options)
    if (fromSchema.length > 0) {
      return fromSchema
    }
  }
  return readOptionList(field.config.options)
}

export function optionByValue(
  options: FieldOption[],
  value: unknown,
): FieldOption | undefined {
  if (value === null || value === undefined) {
    return undefined
  }
  const text = String(value)
  return options.find((option) => option.value === text)
}
