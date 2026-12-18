import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useT } from '@/i18n'
import type { FieldInputProps } from '../types'

const REQUISITE_KEYS = [
  'inn',
  'kpp',
  'ogrn',
  'bank',
  'bik',
  'account',
  'corr_account',
  'address',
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
  const t = useT()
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
      {REQUISITE_KEYS.map((key) => (
        <div key={key} className="grid gap-1">
          <Label htmlFor={id ? `${id}-${key}` : undefined} className="text-xs text-muted-foreground">
            {t.fields.requisites[key === 'corr_account' ? 'corrAccount' : key]}
          </Label>
          <Input
            id={id ? `${id}-${key}` : undefined}
            disabled={disabled}
            value={data[key] ?? ''}
            onChange={(event) => update(key, event.target.value)}
          />
        </div>
      ))}
    </div>
  )
}
