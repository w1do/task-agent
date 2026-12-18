import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { collectionsApi, draftsApi, type DraftOperation, type Field } from '@/api'
import { useCollection, useCollectionVersions, useModules } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { useT } from '@/i18n'
import { CollectionFieldsCard } from './CollectionFieldsCard'
import { BuilderFieldDialogs } from './BuilderFieldDialogs'
import { emptyFieldForm, parseFieldConfig, type FieldFormState } from './fieldFormModel'
import { VersionsCard } from './VersionsCard'

export function CollectionBuilderPage({ slug }: { slug: string }) {
  const t = useT()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const collectionQuery = useCollection(slug)
  const modulesQuery = useModules()
  const versionsQuery = useCollectionVersions(slug)
  const collection = collectionQuery.data
  const activeModules = (modulesQuery.data?.modules ?? []).filter((module) => module.status === 'active')

  const [addOpen, setAddOpen] = useState(false)
  const [addForm, setAddForm] = useState<FieldFormState>(() => emptyFieldForm([]))
  const [editing, setEditing] = useState<Field | null>(null)
  const [editForm, setEditForm] = useState<FieldFormState>(() => emptyFieldForm([]))
  const [removing, setRemoving] = useState<Field | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const openAdd = () => {
    setFormError(null)
    setAddForm({ ...emptyFieldForm(activeModules), order: String(collection?.fields.length ?? 0) })
    setAddOpen(true)
  }

  const openEdit = (field: Field) => {
    setFormError(null)
    setEditForm(emptyFieldForm(activeModules, field))
    setEditing(field)
  }

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['drafts'] })
    await queryClient.invalidateQueries({ queryKey: ['collections'] })
    await queryClient.invalidateQueries({ queryKey: ['navigation'] })
  }

  const createDraft = useMutation({
    mutationFn: (operations: DraftOperation[]) =>
      draftsApi.create({ operations, base_version: collection?.schema_version }),
    onSuccess: async (draft) => {
      await invalidate()
      void navigate({ to: '/admin/drafts/$draftId', params: { draftId: String(draft.id) } })
    },
  })

  const rollback = useMutation({
    mutationFn: (version: number) => collectionsApi.rollback(slug, version),
    onSuccess: async (response) => {
      await invalidate()
      void navigate({
        to: '/admin/drafts/$draftId',
        params: { draftId: String(response.draft.id) },
      })
    },
  })

  const submitAdd = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    try {
      const config = parseFieldConfig(addForm.config, t.admin.builder.configMustBeObject)
      createDraft.mutate([
        {
          op: 'add_field',
          slug,
          key: addForm.key.trim(),
          label: addForm.label.trim(),
          type: addForm.type,
          required: addForm.required,
          config,
          ...(addForm.order.trim() !== '' ? { order: Number(addForm.order) } : {}),
        },
      ])
      setFormError(null)
      setAddOpen(false)
    } catch (error) {
      setFormError(error instanceof Error ? error.message : String(error))
    }
  }

  const submitEdit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!editing) return
    try {
      const config = parseFieldConfig(editForm.config, t.admin.builder.configMustBeObject)
      createDraft.mutate([
        {
          op: 'update_field',
          slug,
          key: editing.key,
          label: editForm.label.trim(),
          type: editForm.type,
          required: editForm.required,
          config,
          ...(editForm.order.trim() !== '' ? { order: Number(editForm.order) } : {}),
        },
      ])
      setFormError(null)
      setEditing(null)
    } catch (error) {
      setFormError(error instanceof Error ? error.message : String(error))
    }
  }

  const removeField = () => {
    if (!removing) return
    createDraft.mutate([{ op: 'remove_field', slug, key: removing.key }])
    setRemoving(null)
  }

  const fields = [...(collection?.fields ?? [])].sort((a, b) => a.order - b.order)

  return (
    <div className="space-y-4">
      <PageHeader
        title={t.admin.builder.title(collection?.name ?? slug)}
        description={collection?.description ?? t.admin.builder.descriptionDefault}
        actions={
          <>
            <Badge variant="outline">v{collection?.schema_version ?? t.common.none}</Badge>
            <Button onClick={openAdd} disabled={activeModules.length === 0}>
              {t.admin.builder.addField}
            </Button>
          </>
        }
      />
      <p className="text-sm text-muted-foreground">
        <Link to="/admin/collections" className="hover:underline">
          {t.admin.builder.allCollections}
        </Link>
        {' · '}
        <Link to="/c/$slug" params={{ slug }} className="hover:underline">
          {t.admin.builder.openSection}
        </Link>
      </p>

      {collectionQuery.error ? (
        <ErrorAlert error={collectionQuery.error} title={t.admin.builder.collectionError} />
      ) : null}
      {modulesQuery.error ? (
        <ErrorAlert error={modulesQuery.error} title={t.admin.builder.modulesError} />
      ) : null}
      {createDraft.error ? (
        <ErrorAlert error={createDraft.error} title={t.admin.builder.createDraftError} />
      ) : null}
      {rollback.error ? (
        <ErrorAlert error={rollback.error} title={t.admin.builder.rollbackError} />
      ) : null}

      {collectionQuery.isLoading ? (
        <LoadingBlock />
      ) : (
        <CollectionFieldsCard fields={fields} onEdit={openEdit} onRemove={setRemoving} />
      )}

      <VersionsCard
        versions={versionsQuery.data?.items ?? []}
        currentVersion={versionsQuery.data?.current_version}
        isLoading={versionsQuery.isLoading}
        rollbackPending={rollback.isPending}
        onRollback={(version) => rollback.mutate(version)}
      />

      <BuilderFieldDialogs
        addOpen={addOpen}
        onAddOpenChange={setAddOpen}
        addForm={addForm}
        onAddFormChange={setAddForm}
        editing={editing}
        onEditingChange={setEditing}
        editForm={editForm}
        onEditFormChange={setEditForm}
        removing={removing}
        onRemovingChange={setRemoving}
        formError={formError}
        modules={activeModules}
        pending={createDraft.isPending}
        onSubmitAdd={submitAdd}
        onSubmitEdit={submitEdit}
        onRemove={removeField}
      />
    </div>
  )
}
