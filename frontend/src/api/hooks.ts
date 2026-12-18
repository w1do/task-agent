import { useInfiniteQuery, useQuery } from '@tanstack/react-query'

import {
  auditApi,
  collectionsApi,
  draftsApi,
  modulesApi,
  navigationApi,
  recordsApi,
  settingsApi,
  usersApi,
} from '@/api'
import type { AuditQuery, RecordQuery } from '@/api'

export function useNavigation() {
  return useQuery({
    queryKey: ['navigation'],
    queryFn: navigationApi.get,
    staleTime: 30_000,
  })
}

export function useCollections() {
  return useQuery({ queryKey: ['collections'], queryFn: collectionsApi.list })
}

export function useCollection(slug: string) {
  return useQuery({
    queryKey: ['collections', slug],
    queryFn: () => collectionsApi.get(slug),
    enabled: Boolean(slug),
  })
}

export function useCollectionVersions(slug: string) {
  return useQuery({
    queryKey: ['collections', slug, 'versions'],
    queryFn: () => collectionsApi.versions(slug),
    enabled: Boolean(slug),
  })
}

export function useRecords(slug: string, query: RecordQuery) {
  return useQuery({
    queryKey: ['records', slug, query],
    queryFn: () => recordsApi.list(slug, query),
    enabled: Boolean(slug),
    placeholderData: (previous) => previous,
  })
}

export function useInfiniteRecords(slug: string, query: RecordQuery) {
  return useInfiniteQuery({
    queryKey: ['records', slug, 'infinite', query],
    queryFn: ({ pageParam }) =>
      recordsApi.list(slug, { ...query, cursor: pageParam ?? undefined }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    enabled: Boolean(slug),
  })
}

export function useDrafts(status?: string) {
  return useQuery({
    queryKey: ['drafts', status ?? 'all'],
    queryFn: () => draftsApi.list(status),
  })
}

export function useDraft(draftId: number) {
  return useQuery({
    queryKey: ['drafts', 'detail', draftId],
    queryFn: () => draftsApi.get(draftId),
    enabled: Number.isFinite(draftId) && draftId > 0,
  })
}

export function useDraftPreview(draftId: number) {
  return useQuery({
    queryKey: ['drafts', 'preview', draftId],
    queryFn: () => draftsApi.preview(draftId),
    enabled: Number.isFinite(draftId) && draftId > 0,
  })
}

export function useModules() {
  return useQuery({ queryKey: ['modules'], queryFn: modulesApi.list })
}

export function useUsers() {
  return useQuery({ queryKey: ['users'], queryFn: usersApi.list })
}

export function useAudit(query: AuditQuery) {
  return useQuery({
    queryKey: ['audit', query],
    queryFn: () => auditApi.list(query),
    placeholderData: (previous) => previous,
  })
}

export function useSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: settingsApi.get })
}
