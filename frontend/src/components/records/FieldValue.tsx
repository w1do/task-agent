import type { Field } from '@/api'
import { Badge } from '@/components/ui/badge'
import { formatMoneyValue } from '@/fields/money'
import { fieldOptions } from '@/fields/options'
import { statusColorClass } from '@/fields/status'
import { useI18n } from '@/i18n'
import { formatNumber } from '@/i18n/format'
import { formatValue } from '@/lib/format'

function listCell(field: Field): string | null {
  const raw = field.ui_schema?.list_cell
  if (typeof raw === 'string' && raw.length > 0) {
    return raw
  }
  if (raw && typeof raw === 'object') {
    const record = raw as Record<string, unknown>
    const widget = record.widget ?? record.type
    return typeof widget === 'string' ? widget : null
  }
  return null
}

function expandedLabel(expanded: unknown): string | null {
  if (!expanded || typeof expanded !== 'object') {
    return null
  }
  const record = expanded as Record<string, unknown>
  const data = record.data
  if (data && typeof data === 'object') {
    const values = Object.values(data as Record<string, unknown>).filter(
      (item) => typeof item === 'string' || typeof item === 'number',
    )
    if (values.length > 0) {
      return String(values[0])
    }
  }
  return typeof record.id === 'number' ? `#${record.id}` : null
}

function refText(value: unknown, expanded?: unknown): string {
  if (Array.isArray(value)) {
    const expandedList = Array.isArray(expanded) ? expanded : []
    return value
      .map((item, index) => {
        const label = expandedLabel(expandedList[index])
        return label ?? (typeof item === 'number' ? `#${item}` : String(item))
      })
      .join(', ')
  }
  return expandedLabel(expanded) ?? (typeof value === 'number' ? `#${value}` : String(value))
}

export function FieldValue({
  field,
  value,
  expanded,
}: {
  field: Field
  value: unknown
  expanded?: unknown
}) {
  const { t, locale } = useI18n()
  if (value === null || value === undefined || value === '') {
    return <span className="text-muted-foreground">{t.common.none}</span>
  }
  const cell = listCell(field)
  const widget = field.ui_schema?.widget
  if ((cell === 'status' || (!cell && field.type === 'status')) && typeof value === 'string') {
    const option = fieldOptions(field).find((item) => item.value === value)
    return (
      <Badge variant="outline" className={statusColorClass(option?.color)}>
        {option?.label ?? value}
      </Badge>
    )
  }
  if (field.type === 'requisites' && typeof value === 'object') {
    const record = value as Record<string, unknown>
    const parts = ['inn', 'kpp', 'ogrn', 'bank']
      .filter((key) => record[key] !== undefined && record[key] !== null && record[key] !== '')
      .map((key) => `${key.toUpperCase()}: ${String(record[key])}`)
    if (parts.length > 0) {
      return <span className="text-xs">{parts.join(', ')}</span>
    }
  }
  if (cell === 'ref' || cell === 'ref_many') {
    return <span>{refText(value, expanded)}</span>
  }
  if (widget === 'money' || field.type === 'money') {
    const currency =
      typeof field.ui_schema?.props?.currency === 'string'
        ? field.ui_schema.props.currency
        : 'RUB'
    return <span className="tabular-nums">{formatMoneyValue(value, currency, locale)}</span>
  }
  if (typeof value === 'number') {
    if (cell === 'number' || widget === 'number') {
      return <span className="tabular-nums">{formatNumber(value, locale)}</span>
    }
    return <span className="tabular-nums">{formatNumber(value, locale)}</span>
  }
  if (typeof value === 'boolean') {
    return <span>{value ? t.common.yes : t.common.no}</span>
  }
  return <span>{formatValue(value)}</span>
}
