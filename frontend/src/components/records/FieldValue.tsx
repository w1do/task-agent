import type { Field } from '@/api'
import { Badge } from '@/components/ui/badge'
import { formatValue } from '@/lib/format'

const STATUS_COLORS: Record<string, string> = {
  blue: 'bg-blue-100 text-blue-800',
  green: 'bg-emerald-100 text-emerald-800',
  amber: 'bg-amber-100 text-amber-900',
  red: 'bg-red-100 text-red-800',
  gray: 'bg-slate-100 text-slate-700',
  purple: 'bg-purple-100 text-purple-800',
}

interface StatusOption {
  value: string
  label?: string
  color?: string
}

function statusOptions(field: Field): StatusOption[] {
  const raw = field.config.options
  if (!Array.isArray(raw)) return []
  return raw.flatMap((item) => {
    if (!item || typeof item !== 'object') return []
    const option = item as Record<string, unknown>
    if (typeof option.value !== 'string') return []
    return [
      {
        value: option.value,
        label: typeof option.label === 'string' ? option.label : undefined,
        color: typeof option.color === 'string' ? option.color : undefined,
      },
    ]
  })
}

export function FieldValue({ field, value }: { field: Field; value: unknown }) {
  if (value === null || value === undefined || value === '') {
    return <span className="text-muted-foreground">—</span>
  }
  if (field.type === 'status' && typeof value === 'string') {
    const option = statusOptions(field).find((item) => item.value === value)
    const colorClass = option?.color ? (STATUS_COLORS[option.color] ?? STATUS_COLORS.gray) : ''
    return (
      <Badge variant="outline" className={colorClass || undefined}>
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
  if (typeof value === 'number') {
    return <span className="tabular-nums">{value.toLocaleString('ru-RU')}</span>
  }
  if (typeof value === 'boolean') {
    return <span>{value ? 'да' : 'нет'}</span>
  }
  return <span>{formatValue(value)}</span>
}
