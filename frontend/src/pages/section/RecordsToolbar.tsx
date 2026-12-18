import type { Dispatch, SetStateAction } from 'react'

import type { Field } from '@/api'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'
import { ActiveFilters } from './ActiveFilters'
import { FILTER_OPERATORS, type FilterRow, type QueryState } from './sectionQuery'

export interface RecordsToolbarProps {
  fields: Field[]
  sortableKeys: string[]
  state: QueryState
  searchInput: string
  setSearchInput: (value: string) => void
  applySearch: () => void
  resetFilters: () => void
  setSortKey: (value: string) => void
  toggleSortDir: () => void
  filterDraft: FilterRow
  setFilterDraft: Dispatch<SetStateAction<FilterRow>>
  addFilter: () => void
  removeFilter: (index: number) => void
}

export function RecordsToolbar({
  fields,
  sortableKeys,
  state,
  searchInput,
  setSearchInput,
  applySearch,
  resetFilters,
  setSortKey,
  toggleSortDir,
  filterDraft,
  setFilterDraft,
  addFilter,
  removeFilter,
}: RecordsToolbarProps) {
  const t = useT()
  return (
    <Card>
      <CardContent className="space-y-4 p-4">
        <div className="flex flex-wrap items-end gap-2">
          <div className="grid gap-1">
            <Label htmlFor="search">{t.section.searchLabel}</Label>
            <Input
              id="search"
              value={searchInput}
              placeholder={t.section.searchPlaceholder}
              onChange={(event) => setSearchInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter') {
                  applySearch()
                }
              }}
              className="w-64"
            />
          </div>
          <Button variant="secondary" onClick={applySearch}>
            {t.section.searchButton}
          </Button>
          <Button variant="ghost" onClick={resetFilters}>
            {t.section.resetButton}
          </Button>
          <div className="ml-auto flex items-end gap-2">
            <div className="grid gap-1">
              <Label htmlFor="sort-key">{t.section.sortLabel}</Label>
              <Select
                id="sort-key"
                value={state.sortKey}
                onChange={(event) => setSortKey(event.target.value)}
                className="w-44"
              >
                <option value="">{t.section.sortDefault}</option>
                {sortableKeys.map((key) => (
                  <option key={key} value={key}>
                    {fields.find((field) => field.key === key)?.label ?? key}
                  </option>
                ))}
              </Select>
            </div>
            <Button variant="outline" onClick={toggleSortDir} disabled={!state.sortKey}>
              {state.sortDir === 'asc' ? t.section.sortAsc : t.section.sortDesc}
            </Button>
          </div>
        </div>

        <div className="flex flex-wrap items-end gap-2">
          <div className="grid gap-1">
            <Label htmlFor="filter-field">{t.section.filterField}</Label>
            <Select
              id="filter-field"
              value={filterDraft.key}
              onChange={(event) =>
                setFilterDraft((current) => ({ ...current, key: event.target.value }))
              }
              className="w-44"
            >
              {fields.map((field) => (
                <option key={field.key} value={field.key}>
                  {field.label}
                </option>
              ))}
            </Select>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="filter-op">{t.section.filterOperator}</Label>
            <Select
              id="filter-op"
              value={filterDraft.op}
              onChange={(event) =>
                setFilterDraft((current) => ({ ...current, op: event.target.value }))
              }
              className="w-40"
            >
              {FILTER_OPERATORS.map((operator) => (
                <option key={operator} value={operator}>
                  {t.section.operators[operator]}
                </option>
              ))}
            </Select>
          </div>
          <div className="grid gap-1">
            <Label htmlFor="filter-value">{t.section.filterValue}</Label>
            <Input
              id="filter-value"
              value={filterDraft.value}
              onChange={(event) =>
                setFilterDraft((current) => ({ ...current, value: event.target.value }))
              }
              className="w-48"
            />
          </div>
          <Button
            variant="outline"
            disabled={!filterDraft.key || filterDraft.value === ''}
            onClick={addFilter}
          >
            {t.section.addFilter}
          </Button>
        </div>

        <ActiveFilters fields={fields} filters={state.filters} onRemove={removeFilter} />
      </CardContent>
    </Card>
  )
}
