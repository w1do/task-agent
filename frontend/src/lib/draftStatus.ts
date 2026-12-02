import type { DraftStatus } from '@/api'

export const DRAFT_STATUS_VARIANTS: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'success' | 'warning'
> = {
  pending: 'warning',
  invalid: 'destructive',
  applied: 'success',
  rejected: 'secondary',
}

export function draftStatusLabel(status: DraftStatus): string {
  switch (status) {
    case 'pending':
      return 'Ожидает'
    case 'invalid':
      return 'Невалидный'
    case 'applied':
      return 'Применён'
    case 'rejected':
      return 'Отклонён'
    default:
      return status
  }
}

export const CLASSIFICATION_VARIANTS: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'success' | 'warning'
> = {
  additive: 'success',
  destructive: 'destructive',
  invalid: 'warning',
}

export function classificationLabel(classification: string): string {
  switch (classification) {
    case 'additive':
      return 'аддитивные изменения'
    case 'destructive':
      return 'деструктивные изменения'
    case 'invalid':
      return 'невалидный черновик'
    default:
      return classification
  }
}
