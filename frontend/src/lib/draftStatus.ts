import type { DraftStatus } from '@/api'
import { getDictionary, getStoredLocale } from '@/i18n/locale'
import type { UiStrings } from '@/i18n/ru'

export const DRAFT_STATUS_VARIANTS: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'success' | 'warning'
> = {
  pending: 'warning',
  invalid: 'destructive',
  applied: 'success',
  rejected: 'secondary',
}

export function draftStatusLabel(
  status: DraftStatus,
  dictionary: UiStrings = getDictionary(getStoredLocale()),
): string {
  const statuses = dictionary.draft.statuses as Record<string, string>
  return statuses[status] ?? status
}

export const CLASSIFICATION_VARIANTS: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'success' | 'warning'
> = {
  additive: 'success',
  destructive: 'destructive',
  invalid: 'warning',
}

export function classificationLabel(
  classification: string,
  dictionary: UiStrings = getDictionary(getStoredLocale()),
): string {
  const classifications = dictionary.draft.classifications as Record<string, string>
  return classifications[classification] ?? classification
}
