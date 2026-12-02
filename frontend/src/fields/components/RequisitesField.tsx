import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import type { FieldInputProps } from '../types'

const REQUISITE_ITEMS = [
  { key: 'inn', label: 'ИНН' },
  { key: 'kpp', label: 'КПП' },
  { key: 'ogrn', label: 'ОГРН' },
  { key: 'bank', label: 'Банк' },
  { key: 'bik', label: 'БИК' },
  { key: 'account', label: 'Расчётный счёт' },
  { key: 'corr_account', label: 'Корр. счёт' },
  { key: 'address', label: 'Адрес' },
] as const

function asRecord(value: unknown): Record<string, string> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return {}
  }
  const result: Record<string, string> = {}
  for (const [key, item] of Object.entries(value as Record<string, unknown>)) {
    if (item !== null && item !== undefined) {
      result[key] = String(item)
    }
  }
  return result
}

export function RequisitesField({ value, onChange, disabled, id }: FieldInputProps) {
  const data = asRecord(value)
  const update = (key: string, next: string) => {
    const updated = { ...data }
    if (next === '') {
      delete updated[key]
    } else {
      updated[key] = next
    }
    onChange(Object.keys(updated).length === 0 ? null : updated)
  }
  return (
    <div id={id} className="grid gap-3 rounded-md border p-3 sm:grid-cols-2">
      {REQUISITE_ITEMS.map((item) => (
        <div key={item.key} className="grid gap-1">
          <Label htmlFor={id ? `${id}-${item.key}` : undefined} className="text-xs text-muted-foreground">
            {item.label}
          </Label>
          <Input
            id={id ? `${id}-${item.key}` : undefined}
            disabled={disabled}
            value={data[item.key] ?? ''}
            onChange={(event) => update(item.key, event.target.value)}
          />
        </div>
      ))}
    </div>
  )
}
