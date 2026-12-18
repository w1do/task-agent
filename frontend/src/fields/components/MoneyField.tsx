import { useState } from 'react'

import { Input } from '@/components/ui/input'
import { formatMoneyInput, parseMoneyInput } from '../money'
import type { FieldInputProps } from '../types'

export function MoneyField({ field, value, onChange, disabled, id }: FieldInputProps) {
  const currency =
    typeof field.ui_schema?.props?.currency === 'string'
      ? field.ui_schema.props.currency
      : typeof field.config.currency === 'string'
        ? field.config.currency
        : 'RUB'
  const [draft, setDraft] = useState<string | null>(null)
  const text = draft ?? formatMoneyInput(value)

  return (
    <div className="flex items-center gap-2">
      <Input
        id={id}
        inputMode="decimal"
        disabled={disabled}
        value={text}
        onFocus={() => setDraft(formatMoneyInput(value))}
        onBlur={() => setDraft(null)}
        onChange={(event) => {
          const next = event.target.value
          setDraft(next)
          const parsed = parseMoneyInput(next)
          if (parsed !== null || next.trim() === '') {
            onChange(parsed)
          }
        }}
      />
      <span className="text-xs text-muted-foreground">{currency}</span>
    </div>
  )
}
