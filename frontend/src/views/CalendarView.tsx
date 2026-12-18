import { useMemo, useState } from 'react'

import type { Field, RecordItem } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Button } from '@/components/ui/button'
import { useI18n } from '@/i18n'
import { formatDate, formatDayNumber, formatMonthTitle, formatWeekday } from '@/i18n/format'
import { useCalendarQuery } from './hooks'
import {
  addDays,
  addMonths,
  dateKey,
  monthGrid,
  periodRange,
  valueDateKey,
  weekDays,
} from './calendarDates'
import { recordTitle, type ViewState } from './viewConfig'

export interface CalendarViewProps {
  slug: string
  fields: Field[]
  state: ViewState
  canWrite: boolean
  onModeChange: (mode: 'month' | 'week') => void
  onEdit: (record: RecordItem) => void
  onCreate?: () => void
}

export function CalendarView({
  slug,
  fields,
  state,
  canWrite,
  onModeChange,
  onEdit,
  onCreate,
}: CalendarViewProps) {
  const { t, locale } = useI18n()
  const [anchor, setAnchor] = useState<Date>(() => new Date())
  const dateField = state.dateField
  const days = useMemo(
    () => (state.mode === 'week' ? weekDays(anchor) : monthGrid(anchor)),
    [anchor, state.mode],
  )
  const range = useMemo(() => periodRange(anchor, state.mode), [anchor, state.mode])
  const query = useCalendarQuery(slug, dateField, range.from, range.to, Boolean(dateField))
  const records = useMemo(() => query.data?.items ?? [], [query.data])
  const byDay = useMemo(() => {
    const groups = new Map<string, RecordItem[]>()
    for (const record of records) {
      const key = dateKeyFromValue(record.data[dateField])
      if (!key) {
        continue
      }
      const list = groups.get(key) ?? []
      list.push(record)
      groups.set(key, list)
    }
    return groups
  }, [records, dateField])

  if (!dateField) {
    return <p className="text-sm text-muted-foreground">{t.views.noDateField}</p>
  }

  const step = (direction: -1 | 1) => {
    setAnchor((current) =>
      state.mode === 'week'
        ? addDays(current, direction * 7)
        : addMonths(current, direction),
    )
  }
  const title =
    state.mode === 'week'
      ? `${formatDate(dateKey(days[0]), locale)} – ${formatDate(dateKey(days[days.length - 1]), locale)}`
      : formatMonthTitle(anchor, locale)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button
          variant="outline"
          size="sm"
          aria-label={t.views.previousPeriod}
          onClick={() => step(-1)}
        >
          ←
        </Button>
        <Button
          variant="outline"
          size="sm"
          aria-label={t.views.nextPeriod}
          onClick={() => step(1)}
        >
          →
        </Button>
        <Button variant="ghost" size="sm" onClick={() => setAnchor(new Date())}>
          {t.views.today}
        </Button>
        <h2 className="text-sm font-semibold" aria-live="polite">
          {title}
        </h2>
        <div className="ml-auto flex gap-1" role="group" aria-label={t.views.kinds.calendar}>
          <Button
            variant={state.mode === 'month' ? 'default' : 'outline'}
            size="sm"
            aria-pressed={state.mode === 'month'}
            onClick={() => onModeChange('month')}
          >
            {t.views.month}
          </Button>
          <Button
            variant={state.mode === 'week' ? 'default' : 'outline'}
            size="sm"
            aria-pressed={state.mode === 'week'}
            onClick={() => onModeChange('week')}
          >
            {t.views.week}
          </Button>
        </div>
      </div>
      {query.error ? <ErrorAlert error={query.error} title={t.views.calendarError} /> : null}
      {query.isLoading ? (
        <LoadingBlock label={t.common.loading} />
      ) : (
        <div
          role="grid"
          aria-label={t.views.kinds.calendar}
          className="grid gap-px overflow-hidden rounded-lg border border-border bg-border"
          style={{ gridTemplateColumns: `repeat(${state.mode === 'week' ? 7 : 7}, minmax(0, 1fr))` }}
        >
          {days.slice(0, 7).map((day) => (
            <div
              key={`weekday-${dateKey(day)}`}
              role="columnheader"
              className="bg-card px-2 py-1 text-xs font-medium text-muted-foreground"
            >
              {formatWeekday(day, locale)}
            </div>
          ))}
          {days.map((day) => {
            const key = dateKey(day)
            const dayRecords = byDay.get(key) ?? []
            return (
              <div
                key={key}
                role="gridcell"
                aria-label={formatDate(key, locale)}
                className="min-h-[88px] bg-card p-1.5 align-top"
              >
                <div className="flex items-center justify-between">
                  <span className="text-xs text-muted-foreground">{formatDayNumber(day, locale)}</span>
                  {canWrite && onCreate ? (
                    <button
                      type="button"
                      className="rounded px-1 text-xs text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      aria-label={`${t.section.createRecord} ${formatDate(key, locale)}`}
                      onClick={onCreate}
                    >
                      +
                    </button>
                  ) : null}
                </div>
                <div className="mt-1 grid gap-1">
                  {dayRecords.map((record) => (
                    <button
                      key={record.id}
                      type="button"
                      className="truncate rounded border border-primary/30 bg-primary/10 px-1.5 py-0.5 text-left text-xs text-primary hover:bg-primary/20 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      onClick={() => onEdit(record)}
                    >
                      {recordTitle(record, fields)}
                    </button>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      )}
      {!query.isLoading && records.length === 0 && !query.error ? (
        <p className="text-xs text-muted-foreground">{t.views.calendarEmpty}</p>
      ) : null}
    </div>
  )
}

function dateKeyFromValue(value: unknown): string | null {
  return valueDateKey(value)
}
