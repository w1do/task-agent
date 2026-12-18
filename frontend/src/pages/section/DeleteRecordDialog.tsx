import type { RecordItem } from '@/api'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { useT } from '@/i18n'

export interface DeleteRecordDialogProps {
  record: RecordItem | null
  pending: boolean
  onClose: () => void
  onConfirm: () => void
}

export function DeleteRecordDialog({
  record,
  pending,
  onClose,
  onConfirm,
}: DeleteRecordDialogProps) {
  const t = useT()
  return (
    <ConfirmDialog
      open={record !== null}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={t.records.deleteTitle(record?.id)}
      description={t.records.deleteDescription}
      confirmLabel={t.records.deleteConfirm}
      destructive
      pending={pending}
      onConfirm={onConfirm}
    />
  )
}
