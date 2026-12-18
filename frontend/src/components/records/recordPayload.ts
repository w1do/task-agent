import type { Field } from '@/api'

function widgetOf(field: Field): string | undefined {
  const widget = field.ui_schema?.widget
  return typeof widget === 'string' ? widget : undefined
}

export function isReadonlyField(field: Field): boolean {
  if (field.type === 'lookup' || field.type === 'rollup') {
    return true
  }
  if (widgetOf(field) === 'readonly') {
    return true
  }
  const computed = field.config.computed
  return (typeof computed === 'string' && computed.trim() !== '') || computed === true
}

function isCheckbox(field: Field): boolean {
  const widget = widgetOf(field)
  return widget === 'checkbox' || field.type === 'boolean' || field.type === 'checkbox'
}

function isList(field: Field): boolean {
  const widget = widgetOf(field)
  return widget === 'multiselect' || widget === 'ref_many' || field.type === 'ref_many'
}

function isObjectValue(field: Field): boolean {
  const widget = widgetOf(field)
  return (
    widget === 'json' ||
    field.type === 'requisites' ||
    field.type === 'json' ||
    field.type === 'object'
  )
}

function isNumberValue(field: Field): boolean {
  const widget = widgetOf(field)
  return (
    widget === 'number' ||
    widget === 'money' ||
    field.type === 'number' ||
    field.type === 'money' ||
    field.type === 'integer'
  )
}

export function initialInputValue(field: Field, raw: unknown): unknown {
  if (isCheckbox(field)) {
    return raw === true
  }
  if (isList(field)) {
    return Array.isArray(raw) ? raw : []
  }
  return raw ?? ''
}

function normalizeValue(field: Field, value: unknown): string {
  if (isCheckbox(field)) {
    return String(value === true)
  }
  if (isList(field)) {
    return JSON.stringify(Array.isArray(value) ? value : [])
  }
  if (isObjectValue(field)) {
    if (value === null || value === undefined || value === '') {
      return 'null'
    }
    if (typeof value === 'string') {
      try {
        return JSON.stringify(JSON.parse(value))
      } catch {
        return value
      }
    }
    return JSON.stringify(value)
  }
  if (isNumberValue(field)) {
    if (value === null || value === undefined || value === '') {
      return 'null'
    }
    const number = Number(value)
    return Number.isFinite(number) ? String(number) : String(value)
  }
  if (value === null || value === undefined) {
    return ''
  }
  return String(value)
}

function payloadValue(field: Field, value: unknown): unknown {
  if (isCheckbox(field)) {
    return value === true
  }
  if (isList(field)) {
    const items = Array.isArray(value) ? value : []
    return items.length === 0 ? null : items
  }
  if (isObjectValue(field)) {
    if (value === null || value === undefined || value === '') {
      return null
    }
    if (typeof value === 'object') {
      return Object.keys(value as Record<string, unknown>).length === 0 ? null : value
    }
    return value
  }
  if (typeof value === 'string') {
    return value.trim() === '' ? null : value
  }
  return value ?? null
}

function isEmptyValue(field: Field, value: unknown): boolean {
  if (isCheckbox(field)) {
    return value !== true
  }
  if (isList(field)) {
    return !Array.isArray(value) || value.length === 0
  }
  if (value === null || value === undefined) {
    return true
  }
  if (typeof value === 'string') {
    return value.trim() === ''
  }
  if (typeof value === 'object') {
    return Object.keys(value as Record<string, unknown>).length === 0
  }
  return false
}

export function buildRecordPayload(
  fields: Field[],
  values: Record<string, unknown>,
  initial?: Record<string, unknown>,
): Record<string, unknown> {
  const creating = initial === undefined
  const payload: Record<string, unknown> = {}
  for (const field of fields) {
    if (isReadonlyField(field)) {
      continue
    }
    const before = normalizeValue(field, initial?.[field.key])
    const after = normalizeValue(field, values[field.key])
    if (before === after) {
      continue
    }
    const next = payloadValue(field, values[field.key])
    if (creating && isEmptyValue(field, next)) {
      continue
    }
    payload[field.key] = next
  }
  return payload
}
