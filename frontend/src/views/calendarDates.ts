export function startOfDay(date: Date): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate())
}

export function addDays(date: Date, days: number): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days)
}

export function addMonths(date: Date, months: number): Date {
  return new Date(date.getFullYear(), date.getMonth() + months, 1)
}

export function dateKey(date: Date): string {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export function mondayOfWeek(date: Date): Date {
  const day = date.getDay()
  const offset = day === 0 ? -6 : 1 - day
  return addDays(startOfDay(date), offset)
}

export function monthGrid(anchor: Date): Date[] {
  const first = new Date(anchor.getFullYear(), anchor.getMonth(), 1)
  const start = mondayOfWeek(first)
  return Array.from({ length: 42 }, (_, index) => addDays(start, index))
}

export function weekDays(anchor: Date): Date[] {
  const start = mondayOfWeek(anchor)
  return Array.from({ length: 7 }, (_, index) => addDays(start, index))
}

export function valueDateKey(value: unknown): string | null {
  if (typeof value !== 'string' || value.trim() === '') {
    return null
  }
  const match = value.match(/^(\d{4}-\d{2}-\d{2})/)
  if (match) {
    return match[1]
  }
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? null : dateKey(date)
}

export function periodRange(anchor: Date, mode: 'month' | 'week'): { from: string; to: string } {
  if (mode === 'week') {
    const days = weekDays(anchor)
    return { from: dateKey(days[0]), to: dateKey(days[days.length - 1]) }
  }
  const days = monthGrid(anchor)
  return { from: dateKey(days[0]), to: dateKey(days[days.length - 1]) }
}
