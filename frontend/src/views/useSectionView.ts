import { useCallback, useMemo } from 'react'
import { useNavigate, useSearch } from '@tanstack/react-router'

import type { Field, View } from '@/api'
import { useViewsList } from './hooks'
import {
  resolveViewState,
  searchFromState,
  searchFromView,
  type ViewKind,
  type ViewState,
} from './viewConfig'

export function useSectionView(
  slug: string,
  fields: Field[],
  fallbackKind: string | undefined,
) {
  const rawSearch = useSearch({ strict: false }) as Record<string, unknown>
  const navigate = useNavigate()
  const viewsQuery = useViewsList(slug)
  const views = useMemo(() => viewsQuery.data?.items ?? [], [viewsQuery.data])
  const state = useMemo(
    () => resolveViewState(rawSearch, views, fields, fallbackKind),
    [rawSearch, views, fields, fallbackKind],
  )

  const go = useCallback(
    (search: Record<string, unknown>) => {
      void navigate({ to: '/c/$slug', params: { slug }, search, replace: true })
    },
    [navigate, slug],
  )

  const update = useCallback(
    (next: ViewState) => {
      go(searchFromState(next))
    },
    [go],
  )

  const patch = useCallback(
    (changes: Partial<ViewState>) => {
      update({ ...state, ...changes })
    },
    [state, update],
  )

  const applyView = useCallback(
    (view: View) => {
      go(searchFromView(view))
    },
    [go],
  )

  const setKind = useCallback(
    (kind: ViewKind) => {
      patch({ kind })
    },
    [patch],
  )

  return {
    state,
    views,
    viewsQuery,
    update,
    patch,
    applyView,
    setKind,
  }
}
