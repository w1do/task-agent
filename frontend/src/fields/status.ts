import type { Field } from '@/api'
import { fieldOptions } from './options'

export const STATUS_COLOR_CLASSES: Record<string, string> = {
  blue: 'border-sky-400/30 bg-sky-400/10 text-sky-300',
  green: 'border-primary/30 bg-primary/10 text-primary',
  lime: 'border-primary/30 bg-primary/10 text-primary',
  amber: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  yellow: 'border-amber-400/30 bg-amber-400/10 text-amber-300',
  red: 'border-destructive/40 bg-destructive/10 text-destructive',
  gray: 'border-border bg-muted text-muted-foreground',
  purple: 'border-violet-400/30 bg-violet-400/10 text-violet-300',
}

export function statusColorClass(color: string | undefined): string {
  return (color && STATUS_COLOR_CLASSES[color]) || STATUS_COLOR_CLASSES.gray
}

export function statusLabel(field: Field, value: unknown): string | null {
  if (value === null || value === undefined) {
    return null
  }
  const options = fieldOptions(field)
  const match = options.find((option) => option.value === String(value))
  return match?.label ?? String(value)
}
