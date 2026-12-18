import type { Field, ModuleInfo } from '@/api'

export interface FieldFormState {
  key: string
  label: string
  type: string
  required: boolean
  order: string
  config: string
}

export function emptyFieldForm(modules: ModuleInfo[], field?: Field): FieldFormState {
  return {
    key: field?.key ?? '',
    label: field?.label ?? '',
    type: field?.type ?? modules[0]?.name ?? 'text',
    required: field?.required ?? false,
    order: field ? String(field.order) : '',
    config: JSON.stringify(field?.config ?? {}, null, 2),
  }
}

export function parseFieldConfig(text: string, message: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(text)
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error(message)
  }
  return parsed as Record<string, unknown>
}
