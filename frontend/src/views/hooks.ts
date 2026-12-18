import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import type { BoardQuery, View } from '@/api'
import type { ViewKind } from './viewConfig'
import {
  createView,
  deleteView,
  fetchBoard,
  fetchCalendarRecords,
  listViews,
  moveRecord,
  setDefaultView,
  updateView,
} from './data'

export function useViewsList(slug: string) {
  return useQuery({
    queryKey: ['views', slug],
    queryFn: () => listViews(slug),
    enabled: Boolean(slug),
  })
}

export function useBoardQuery(slug: string, query: BoardQuery) {
  return useQuery({
    queryKey: ['board', slug, query],
    queryFn: () => fetchBoard(slug, query),
    enabled: Boolean(slug && query.group_by),
    placeholderData: (previous) => previous,
  })
}

export function useCalendarQuery(
  slug: string,
  dateField: string,
  from: string,
  to: string,
  enabled: boolean,
) {
  return useQuery({
    queryKey: ['calendar', slug, dateField, from, to],
    queryFn: () => fetchCalendarRecords(slug, dateField, from, to),
    enabled: enabled && Boolean(slug && dateField),
    placeholderData: (previous) => previous,
  })
}

export function useMoveRecord(slug: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ recordId, values }: { recordId: number; values: Record<string, unknown> }) =>
      moveRecord(slug, recordId, values),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['board', slug] })
      await queryClient.invalidateQueries({ queryKey: ['records', slug] })
    },
  })
}

export function useViewMutations(slug: string) {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['views', slug] })

  const createMutation = useMutation({
    mutationFn: (payload: { name: string; kind: ViewKind; config: View['config']; shared: boolean; is_default: boolean }) =>
      createView(slug, payload),
    onSuccess: invalidate,
  })

  const updateMutation = useMutation({
    mutationFn: ({ viewId, payload }: { viewId: number; payload: Parameters<typeof updateView>[2] }) =>
      updateView(slug, viewId, payload),
    onSuccess: invalidate,
  })

  const deleteMutation = useMutation({
    mutationFn: (viewId: number) => deleteView(slug, viewId),
    onSuccess: invalidate,
  })

  const defaultMutation = useMutation({
    mutationFn: (viewId: number) => setDefaultView(slug, viewId),
    onSuccess: invalidate,
  })

  return { createMutation, updateMutation, deleteMutation, defaultMutation }
}
