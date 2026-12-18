import { useEffect, useState } from 'react'

import { recordsApi } from '@/api'
import type { Field, RecordItem } from '@/api'

export function refTarget(field: Field): string | null {
  const props = field.ui_schema?.props
  const fromProps =
    props && typeof props.target === 'string' && props.target.length > 0 ? props.target : null
  if (fromProps) {
    return fromProps
  }
  const configTarget = field.config.target ?? field.config.target_collection
  return typeof configTarget === 'string' && configTarget.length > 0 ? configTarget : null
}

export function recordLabel(record: RecordItem): string {
  const data = record.data ?? {}
  for (const key of ['title', 'name', 'label', 'email', 'phone', 'first_name']) {
    const value = data[key]
    if (typeof value === 'string' && value.trim() !== '') {
      return value
    }
    if (typeof value === 'number') {
      return String(value)
    }
  }
  for (const value of Object.values(data)) {
    if (typeof value === 'string' && value.trim() !== '') {
      return value
    }
    if (typeof value === 'number') {
      return String(value)
    }
  }
  return `#${record.id}`
}

export function useRefSearch(target: string | null, query: string, enabled: boolean) {
  const [items, setItems] = useState<RecordItem[]>([])
  const [loading, setLoading] = useState(false)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!target || !enabled) {
      return
    }
    let cancelled = false
    const timer = window.setTimeout(async () => {
      setLoading(true)
      setFailed(false)
      try {
        const response = await recordsApi.list(target, {
          q: query.trim() || undefined,
          limit: 20,
        })
        if (!cancelled) {
          setItems(response.items)
        }
      } catch {
        if (!cancelled) {
          setItems([])
          setFailed(true)
        }
      } finally {
        if (!cancelled) {
          setLoading(false)
        }
      }
    }, 200)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [target, query, enabled])

  return { items, loading, failed }
}
