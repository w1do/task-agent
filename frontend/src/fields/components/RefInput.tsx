import { useEffect, useMemo, useState } from 'react'

import { recordsApi } from '@/api'
import type { Field, RecordItem } from '@/api'
import { VirtualList } from '@/components/VirtualList'
import { Input } from '@/components/ui/input'
import { useT } from '@/i18n'
import { recordLabel, refTarget, useRefSearch } from '../useRefSearch'

export interface RefInputProps {
  field: Field
  value: unknown
  onChange: (value: number | number[] | null) => void
  disabled?: boolean
  id?: string
  multiple: boolean
}

function selectedIds(value: unknown, multiple: boolean): number[] {
  if (multiple) {
    return Array.isArray(value)
      ? value.filter((item): item is number => typeof item === 'number')
      : []
  }
  return typeof value === 'number' ? [value] : []
}

export function RefInput({ field, value, onChange, disabled, id, multiple }: RefInputProps) {
  const t = useT()
  const target = refTarget(field)
  const ids = selectedIds(value, multiple)
  const idsKey = useMemo(() => ids.join(','), [ids])
  const [query, setQuery] = useState('')
  const [open, setOpen] = useState(false)
  const [labels, setLabels] = useState<Record<number, string>>({})
  const { items, loading, failed } = useRefSearch(target, query, open && !disabled)
  const listId = id ? `${id}-listbox` : undefined

  useEffect(() => {
    if (!target) {
      return
    }
    let cancelled = false
    const pendingIds = idsKey
      .split(',')
      .filter((part) => part !== '')
      .map(Number)
    for (const recordId of pendingIds) {
      recordsApi
        .get(target, recordId)
        .then((record) => {
          if (!cancelled) {
            setLabels((current) =>
              current[recordId]
                ? current
                : { ...current, [recordId]: recordLabel(record) },
            )
          }
        })
        .catch(() => undefined)
    }
    return () => {
      cancelled = true
    }
  }, [target, idsKey])

  const labelFor = (recordId: number): string => {
    const fromState = labels[recordId]
    if (fromState) {
      return fromState
    }
    const found = items.find((record) => record.id === recordId)
    return found ? recordLabel(found) : `#${recordId}`
  }

  const toggle = (record: RecordItem) => {
    setLabels((current) => ({ ...current, [record.id]: recordLabel(record) }))
    if (multiple) {
      const next = ids.includes(record.id)
        ? ids.filter((item) => item !== record.id)
        : [...ids, record.id]
      onChange(next.length === 0 ? null : next)
      return
    }
    onChange(record.id)
    setQuery('')
    setOpen(false)
  }

  return (
    <div className="grid gap-1">
      {ids.length > 0 ? (
        <div className="flex flex-wrap gap-1">
          {ids.map((recordId) => (
            <span
              key={recordId}
              className="inline-flex items-center gap-1 rounded-full border border-border bg-muted px-2 py-0.5 text-xs"
            >
              {labelFor(recordId)}
              <button
                type="button"
                aria-label={`${t.fields.clear} ${labelFor(recordId)}`}
                disabled={disabled}
                className="text-muted-foreground hover:text-foreground"
                onClick={() => {
                  if (multiple) {
                    const next = ids.filter((item) => item !== recordId)
                    onChange(next.length === 0 ? null : next)
                  } else {
                    onChange(null)
                  }
                }}
              >
                ×
              </button>
            </span>
          ))}
        </div>
      ) : null}
      <Input
        id={id}
        role="combobox"
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        disabled={disabled || !target}
        value={query}
        placeholder={target ? t.fields.searchPlaceholder : t.fields.noTarget}
        onFocus={() => setOpen(true)}
        onBlur={() => window.setTimeout(() => setOpen(false), 150)}
        onChange={(event) => {
          setQuery(event.target.value)
          setOpen(true)
        }}
      />
      {open && target ? (
        <div id={listId} className="grid gap-1">
          {loading ? (
            <p className="px-2 py-1 text-xs text-muted-foreground">{t.fields.searchLoading}</p>
          ) : null}
          {failed ? <p className="px-2 py-1 text-xs text-destructive">{t.errors.error}</p> : null}
          {!loading && !failed && items.length === 0 ? (
            <p className="px-2 py-1 text-xs text-muted-foreground">{t.fields.searchEmpty}</p>
          ) : null}
          {items.length > 0 ? (
            <VirtualList
              items={items}
              estimateSize={34}
              className="max-h-48 rounded-md border border-border bg-card p-1 text-sm"
              role="listbox"
              getKey={(record) => record.id}
              renderItem={(record) => {
                const selected = ids.includes(record.id)
                return (
                  <button
                    key={record.id}
                    type="button"
                    role="option"
                    aria-selected={selected}
                    className="flex w-full items-center justify-between rounded px-2 py-1 text-left text-sm hover:bg-accent"
                    onMouseDown={(event) => event.preventDefault()}
                    onClick={() => toggle(record)}
                  >
                    <span>{recordLabel(record)}</span>
                    {selected ? <span className="text-primary">✓</span> : null}
                  </button>
                )
              }}
            />
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
