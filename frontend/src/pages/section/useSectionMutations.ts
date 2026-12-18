import { useMutation, useQueryClient } from '@tanstack/react-query'

import { recordsApi } from '@/api'

export function useSectionMutations(slug: string) {
  const queryClient = useQueryClient()
  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['records', slug] })
    await queryClient.invalidateQueries({ queryKey: ['board', slug] })
  }

  const createMutation = useMutation({
    mutationFn: (values: Record<string, unknown>) => recordsApi.create(slug, values),
    onSuccess: invalidate,
  })

  const updateMutation = useMutation({
    mutationFn: ({ recordId, values }: { recordId: number; values: Record<string, unknown> }) =>
      recordsApi.update(slug, recordId, values),
    onSuccess: invalidate,
  })

  const deleteMutation = useMutation({
    mutationFn: (recordId: number) => recordsApi.remove(slug, recordId),
    onSuccess: invalidate,
  })

  return { createMutation, updateMutation, deleteMutation }
}
