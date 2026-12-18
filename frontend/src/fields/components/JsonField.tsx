import { useState } from 'react'

import { Textarea } from '@/components/ui/textarea'
import { useT } from '@/i18n'
import type { FieldInputProps } from '../types'

function jsonText(value: unknown): string {
  if (value === null || value === undefined || value === '') {
    return ''
  }
  if (typeof value === 'string') {
    return value
  }
  return JSON.stringify(value, null, 2)
}

export function JsonField({ value, onChange, disabled, id }: FieldInputProps) {
  const t = useT()
  const [draft, setDraft] = useState<string | null>(null)
  const [invalid, setInvalid] = useState(false)
  const text = draft ?? jsonText(value)

  return (
    <div className="grid gap-1">
      <Textarea
        id={id}
        rows={4}
        disabled={disabled}
        value={text}
        placeholder={t.fields.jsonPlaceholder}
        onFocus={() => setDraft(jsonText(value))}
        onBlur={() => {
          setDraft(null)
          setInvalid(false)
        }}
        onChange={(event) => {
          const next = event.target.value
          setDraft(next)
          if (next.trim() === '') {
            setInvalid(false)
            onChange(null)
            return
          }
          try {
            onChange(JSON.parse(next))
            setInvalid(false)
          } catch {
            setInvalid(true)
          }
        }}
      />
      {invalid ? (
        <p role="alert" className="text-xs text-destructive">
          {t.fields.invalidJson}
        </p>
      ) : null}
    </div>
  )
}
