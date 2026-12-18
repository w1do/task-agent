import { useMemo, useState } from 'react'

import type { Field, RecordQuery } from '@/api'
import { useInfiniteRecords } from '@/api/hooks'
import {
  formatFilter,
  formatSort,
  parseFilter,
  parseSort,
  type ViewState,
} from '@/views/viewConfig'
import type { FilterRow, QueryState } from './sectionQuery'

const PAGE_LIMIT = 50

export function useSectionRecords(
  slug: string,
  state: ViewState,
  update: (next: ViewState) => void,
  fields: Field[],
) {
  const [searchDraft, setSearchDraft] = useState<string | null>(null)
  const [filterDraft, setFilterDraft] = useState<FilterRow>(() => ({
    key: formsFirstKey(fields),
    op: 'eq',
    value: '',
  }))

  const searchInput = searchDraft ?? state.q
  const setSearchInput = (value: string) => setSearchDraft(value)

  const activeFilterDraft = filterDraft.key
    ? filterDraft
    : { ...filterDraft, key: formsFirstKey(fields) }

  const query = useMemo<RecordQuery>(
    () => ({
      q: state.q || undefined,
      filter: state.filters.length > 0 ? state.filters : undefined,
      sort: state.sort || undefined,
      limit: PAGE_LIMIT,
    }),
    [state.q, state.filters, state.sort],
  )
  const recordsQuery = useInfiniteRecords(slug, query)
  const records = useMemo(
    () => recordsQuery.data?.pages.flatMap((page) => page.items) ?? [],
    [recordsQuery.data],
  )
  const total = recordsQuery.data?.pages[0]?.total ?? 0
  const parsedFilters = useMemo(
    () =>
      state.filters.flatMap((raw) => {
        const parsed = parseFilter(raw)
        return parsed ? [parsed] : []
      }),
    [state.filters],
  )
  const parsedSort = parseSort(state.sort)
  const queryState: QueryState = {
    q: state.q,
    filters: parsedFilters,
    sortKey: parsedSort.key,
    sortDir: parsedSort.dir,
    limit: PAGE_LIMIT,
    offset: 0,
  }

  const applySearch = () => {
    update({ ...state, q: searchInput.trim() })
    setSearchDraft(null)
  }

  const resetFilters = () => {
    setSearchDraft(null)
    update({ ...state, q: '', filters: [] })
  }

  const setSortKey = (sortKey: string) => {
    update({ ...state, sort: formatSort(sortKey, parsedSort.dir) })
  }

  const toggleSortDir = () => {
    if (!parsedSort.key) {
      return
    }
    update({
      ...state,
      sort: formatSort(
        parsedSort.key,
        parsedSort.dir === 'asc' ? 'desc' : 'asc',
      ),
    })
  }

  const addFilter = () => {
    if (!activeFilterDraft.key || activeFilterDraft.value === '') {
      return
    }
    update({
      ...state,
      filters: [...state.filters, formatFilter(activeFilterDraft)],
    })
    setFilterDraft((current) => ({ ...current, key: activeFilterDraft.key, value: '' }))
  }

  const removeFilter = (index: number) => {
    update({
      ...state,
      filters: state.filters.filter((_, itemIndex) => itemIndex !== index),
    })
  }

  return {
    state: queryState,
    recordsQuery,
    records,
    total,
    hasNextPage: Boolean(recordsQuery.hasNextPage),
    isFetchingNextPage: recordsQuery.isFetchingNextPage,
    fetchNextPage: () => {
      void recordsQuery.fetchNextPage()
    },
    searchInput,
    setSearchInput,
    filterDraft: activeFilterDraft,
    setFilterDraft,
    applySearch,
    resetFilters,
    setSortKey,
    toggleSortDir,
    addFilter,
    removeFilter,
  }
}

function formsFirstKey(fields: Field[]): string {
  return fields[0]?.key ?? ''
}
