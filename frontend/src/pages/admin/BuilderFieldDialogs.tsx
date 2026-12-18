import type { FormEvent } from 'react'

import type { Field, ModuleInfo } from '@/api'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { Dialog } from '@/components/ui/dialog'
import { useT } from '@/i18n'
import { FieldForm } from './FieldForm'
import type { FieldFormState } from './fieldFormModel'

export interface BuilderFieldDialogsProps {
  addOpen: boolean
  onAddOpenChange: (open: boolean) => void
  addForm: FieldFormState
  onAddFormChange: (form: FieldFormState) => void
  editing: Field | null
  onEditingChange: (field: Field | null) => void
  editForm: FieldFormState
  onEditFormChange: (form: FieldFormState) => void
  removing: Field | null
  onRemovingChange: (field: Field | null) => void
  formError: string | null
  modules: ModuleInfo[]
  pending: boolean
  onSubmitAdd: (event: FormEvent<HTMLFormElement>) => void
  onSubmitEdit: (event: FormEvent<HTMLFormElement>) => void
  onRemove: () => void
}

export function BuilderFieldDialogs({
  addOpen,
  onAddOpenChange,
  addForm,
  onAddFormChange,
  editing,
  onEditingChange,
  editForm,
  onEditFormChange,
  removing,
  onRemovingChange,
  formError,
  modules,
  pending,
  onSubmitAdd,
  onSubmitEdit,
  onRemove,
}: BuilderFieldDialogsProps) {
  const t = useT()
  return (
    <>
      <Dialog
        open={addOpen}
        onOpenChange={onAddOpenChange}
        title={t.admin.builder.newFieldTitle}
        description={t.admin.builder.newFieldDescription}
      >
        <FieldForm
          form={addForm}
          setForm={onAddFormChange}
          modules={modules}
          lockKey={false}
          error={formError}
          pending={pending}
          submitLabel={t.admin.builder.submitCreate}
          onSubmit={onSubmitAdd}
          onCancel={() => onAddOpenChange(false)}
        />
      </Dialog>

      <Dialog
        open={editing !== null}
        onOpenChange={(open) => {
          if (!open) onEditingChange(null)
        }}
        title={t.admin.builder.editFieldTitle(editing?.label ?? '')}
      >
        <FieldForm
          form={editForm}
          setForm={onEditFormChange}
          modules={modules}
          lockKey
          error={formError}
          pending={pending}
          submitLabel={t.admin.builder.submitCreate}
          onSubmit={onSubmitEdit}
          onCancel={() => onEditingChange(null)}
        />
      </Dialog>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => {
          if (!open) onRemovingChange(null)
        }}
        title={t.admin.builder.deleteFieldTitle(removing?.label ?? '')}
        description={t.admin.builder.deleteFieldDescription}
        confirmLabel={t.admin.builder.deleteFieldConfirm}
        destructive
        pending={pending}
        onConfirm={onRemove}
      />
    </>
  )
}
