import type { Field } from '@/api'
import { useT } from '@/i18n'
import type { FilterRow } from './sectionQuery'

export interface ActiveFiltersProps {
  fields: Field[]
  filters: FilterRow[]
  onRemove: (index: number) => void
}

export function ActiveFilters({ fields, filters, onRemove }: ActiveFiltersProps) {
  const t = useT()
  if (filters.length === 0) {
    return null
  }
  return (
    <ul className="flex flex-wrap gap-2" aria-label={t.section.activeFilters}>
      {filters.map((filter, index) => (
        <li
          key={`${filter.key}-${filter.op}-${filter.value}-${index}`}
          className="flex items-center gap-1 rounded-full border border-border bg-muted px-3 py-1 text-xs"
        >
          <span>
            {fields.find((field) => field.key === filter.key)?.label ?? filter.key}{' '}
            {t.section.operators[filter.op as keyof typeof t.section.operators] ?? filter.op} «{filter.value}»
          </span>
          <button
            type="button"
            aria-label={t.section.removeFilter}
            className="text-muted-foreground hover:text-foreground"
            onClick={() => onRemove(index)}
          >
            ×
          </button>
        </li>
      ))}
    </ul>
  )
}
