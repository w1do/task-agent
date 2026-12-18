import type { Field } from '@/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import {
  FILTER_OPERATORS,
  filterKind,
  filterableFields,
  operatorsForFilter,
  type FilterCondition,
} from './viewConfig'

export interface FilterBuilderProps {
  fields: Field[]
  filters: FilterCondition[]
  onChange: (filters: FilterCondition[]) => void
}

function newCondition(fields: Field[]): FilterCondition {
  const field = filterableFields(fields)[0]
  const kind = field ? filterKind(field) : 'text'
  const op = operatorsForFilter(kind)[0]
  return { key: field?.key ?? '', op, value: '' }
}

export function FilterBuilder({ fields, filters, onChange }: FilterBuilderProps) {
  const t = useT()
  const available = filterableFields(fields)
  const update = (index: number, patch: Partial<FilterCondition>) => {
    onChange(filters.map((item, itemIndex) => (itemIndex === index ? { ...item, ...patch } : item)))
  }
  return (
    <fieldset className="grid gap-2">
      <legend className="text-sm font-medium">{t.views.filtersLabel}</legend>
      {available.length === 0 ? (
        <p className="text-xs text-muted-foreground">{t.views.noFilterFields}</p>
      ) : null}
      {filters.map((condition, index) => {
        const field = fields.find((item) => item.key === condition.key) ?? available[0]
        const operators = operatorsForFilter(field ? filterKind(field) : 'text')
        return (
          <div key={`${index}-${condition.key}`} className="flex flex-wrap items-end gap-2">
            <div className="grid gap-1">
              <Label htmlFor={`view-filter-key-${index}`}>{t.views.filterField}</Label>
              <Select
                id={`view-filter-key-${index}`}
                value={condition.key}
                onChange={(event) => {
                  const nextField = fields.find((item) => item.key === event.target.value)
                  const nextOperators = operatorsForFilter(nextField ? filterKind(nextField) : 'text')
                  update(index, {
                    key: event.target.value,
                    op: nextOperators.includes(condition.op) ? condition.op : nextOperators[0],
                  })
                }}
                className="w-40"
              >
                {available.map((item) => (
                  <option key={item.key} value={item.key}>
                    {item.label}
                  </option>
                ))}
              </Select>
            </div>
            <div className="grid gap-1">
              <Label htmlFor={`view-filter-op-${index}`}>{t.views.filterOperator}</Label>
              <Select
                id={`view-filter-op-${index}`}
                value={condition.op}
                onChange={(event) => update(index, { op: event.target.value })}
                className="w-36"
              >
                {(FILTER_OPERATORS as readonly string[])
                  .filter((operator) => operators.includes(operator))
                  .map((operator) => (
                    <option key={operator} value={operator}>
                      {t.section.operators[operator as keyof typeof t.section.operators] ?? operator}
                    </option>
                  ))}
              </Select>
            </div>
            <div className="grid gap-1">
              <Label htmlFor={`view-filter-value-${index}`}>{t.views.filterValue}</Label>
              <Input
                id={`view-filter-value-${index}`}
                value={condition.value}
                onChange={(event) => update(index, { value: event.target.value })}
                className="w-44"
              />
            </div>
            <Button
              variant="ghost"
              size="sm"
              aria-label={t.views.removeFilter}
              onClick={() => onChange(filters.filter((_, itemIndex) => itemIndex !== index))}
            >
              ×
            </Button>
          </div>
        )
      })}
      <div>
        <Button
          variant="outline"
          size="sm"
          disabled={available.length === 0}
          onClick={() => onChange([...filters, newCondition(fields)])}
        >
          {t.views.addFilter}
        </Button>
      </div>
    </fieldset>
  )
}
