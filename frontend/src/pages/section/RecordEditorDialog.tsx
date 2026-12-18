import type { Field, RecordItem } from '@/api'
import { RecordForm } from '@/components/records/RecordForm'
import { Dialog } from '@/components/ui/dialog'
import { useT } from '@/i18n'

export type RecordEditorState =
  | { mode: 'create' }
  | { mode: 'edit'; record: RecordItem }
  | null

export interface RecordEditorDialogProps {
  editor: RecordEditorState
  fields: Field[]
  pending: boolean
  onClose: () => void
  onSubmitCreate: (values: Record<string, unknown>) => Promise<void>
  onSubmitUpdate: (recordId: number, values: Record<string, unknown>) => Promise<void>
}

export function RecordEditorDialog({
  editor,
  fields,
  pending,
  onClose,
  onSubmitCreate,
  onSubmitUpdate,
}: RecordEditorDialogProps) {
  const t = useT()
  return (
    <Dialog
      open={editor !== null}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
      title={
        editor?.mode === 'edit'
          ? t.records.formTitleEdit(editor.record.id)
          : t.records.formTitleCreate
      }
    >
      {editor ? (
        <RecordForm
          key={editor.mode === 'edit' ? `record-${editor.record.id}` : 'new'}
          fields={fields}
          initial={editor.mode === 'edit' ? editor.record.data : undefined}
          submitLabel={
            editor.mode === 'edit' ? t.records.formSubmitEdit : t.records.formSubmitCreate
          }
          pending={pending}
          onCancel={onClose}
          onSubmit={async (values) => {
            if (editor.mode === 'edit') {
              await onSubmitUpdate(editor.record.id, values)
            } else {
              await onSubmitCreate(values)
            }
          }}
        />
      ) : null}
    </Dialog>
  )
}
