import { Input } from '@/components/ui/input'
import type { FieldInputProps } from '../types'

function colorValue(value: unknown): string {
  if (typeof value === 'string' && /^#[0-9a-fA-F]{6}$/.test(value)) {
    return value
  }
  return '#b6f23a'
}

export function ColorField({ value, onChange, disabled, id }: FieldInputProps) {
  const current = typeof value === 'string' ? value : ''
  return (
    <div className="flex items-center gap-2">
      <input
        type="color"
        aria-label={id ? `${id}-color` : undefined}
        disabled={disabled}
        value={colorValue(value)}
        onChange={(event) => onChange(event.target.value)}
        className="h-9 w-12 cursor-pointer rounded-md border border-input bg-background p-1"
      />
      <Input
        id={id}
        disabled={disabled}
        value={current}
        placeholder="#B6F23A"
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  )
}
