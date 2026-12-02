import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { collectionsApi, draftsApi } from '@/api'
import type { DraftOperation, Field, ModuleInfo } from '@/api'
import { useCollection, useCollectionVersions, useModules } from '@/api/hooks'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'

interface FieldFormState {
  key: string
  label: string
  type: string
  required: boolean
  order: string
  config: string
}

function emptyFieldForm(modules: ModuleInfo[], field?: Field): FieldFormState {
  return {
    key: field?.key ?? '',
    label: field?.label ?? '',
    type: field?.type ?? modules[0]?.name ?? 'text',
    required: field?.required ?? false,
    order: field ? String(field.order) : '',
    config: JSON.stringify(field?.config ?? {}, null, 2),
  }
}

function parseConfig(text: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(text)
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw new Error('Конфигурация поля должна быть JSON-объектом')
  }
  return parsed as Record<string, unknown>
}

export function CollectionBuilderPage({ slug }: { slug: string }) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const collectionQuery = useCollection(slug)
  const modulesQuery = useModules()
  const versionsQuery = useCollectionVersions(slug)
  const collection = collectionQuery.data
  const activeModules = (modulesQuery.data?.modules ?? []).filter(
    (module) => module.status === 'active',
  )

  const [addOpen, setAddOpen] = useState(false)
  const [addForm, setAddForm] = useState<FieldFormState>(() => emptyFieldForm([]))
  const [editing, setEditing] = useState<Field | null>(null)
  const [editForm, setEditForm] = useState<FieldFormState>(() => emptyFieldForm([]))
  const [removing, setRemoving] = useState<Field | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  const openAdd = () => {
    setFormError(null)
    setAddForm({
      ...emptyFieldForm(activeModules),
      order: String(collection?.fields.length ?? 0),
    })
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
      const config = parseConfig(addForm.config)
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
      const config = parseConfig(editForm.config)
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
        title={`Конструктор: ${collection?.name ?? slug}`}
        description={
          collection?.description ??
          'Добавление, изменение и удаление полей создаёт черновик схемы'
        }
        actions={
          <>
            <Badge variant="outline">v{collection?.schema_version ?? '—'}</Badge>
            <Button onClick={openAdd} disabled={activeModules.length === 0}>
              Добавить поле
            </Button>
          </>
        }
      />
      <p className="text-sm text-muted-foreground">
        <Link to="/admin/collections" className="hover:underline">
          ← Все коллекции
        </Link>
        {' · '}
        <Link to="/c/$slug" params={{ slug }} className="hover:underline">
          Открыть раздел
        </Link>
      </p>

      {collectionQuery.error ? <ErrorAlert error={collectionQuery.error} title="Коллекция недоступна" /> : null}
      {modulesQuery.error ? <ErrorAlert error={modulesQuery.error} title="Не удалось загрузить модули" /> : null}
      {createDraft.error ? <ErrorAlert error={createDraft.error} title="Не удалось создать черновик" /> : null}
      {rollback.error ? <ErrorAlert error={rollback.error} title="Не удалось создать черновик отката" /> : null}

      {collectionQuery.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Поля коллекции</CardTitle>
            <CardDescription>
              Ввод записи рендерится компонентом из манифеста модуля поля.
            </CardDescription>
          </CardHeader>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Ключ</TableHead>
                  <TableHead>Подпись</TableHead>
                  <TableHead>Тип / модуль</TableHead>
                  <TableHead>Статус модуля</TableHead>
                  <TableHead>Обяз.</TableHead>
                  <TableHead>Порядок</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {fields.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={7} className="py-10 text-center text-muted-foreground">
                      Полей нет — добавьте первое поле
                    </TableCell>
                  </TableRow>
                ) : (
                  fields.map((field) => (
                    <TableRow key={field.id}>
                      <TableCell className="font-mono text-xs">{field.key}</TableCell>
                      <TableCell>{field.label}</TableCell>
                      <TableCell className="text-xs">
                        {field.type}
                        <span className="text-muted-foreground">
                          {field.module?.input_component ? ` → ${field.module.input_component}` : ''}
                        </span>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            field.module?.status === 'active'
                              ? 'success'
                              : field.module?.status === 'missing'
                                ? 'destructive'
                                : 'warning'
                          }
                        >
                          {field.module?.status ?? 'missing'}
                        </Badge>
                      </TableCell>
                      <TableCell>{field.required ? 'да' : 'нет'}</TableCell>
                      <TableCell>{field.order}</TableCell>
                      <TableCell className="text-right">
                        <Button variant="ghost" size="sm" onClick={() => openEdit(field)}>
                          Изменить
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-destructive"
                          onClick={() => setRemoving(field)}
                        >
                          Удалить
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Версии схемы</CardTitle>
          <CardDescription>Откат создаёт черновик; применяется он отдельно.</CardDescription>
        </CardHeader>
        <CardContent className="p-0">
          {versionsQuery.isLoading ? (
            <LoadingBlock />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Версия</TableHead>
                  <TableHead>Операция</TableHead>
                  <TableHead>Автор</TableHead>
                  <TableHead>Создана</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {versionsQuery.data?.items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={5} className="py-8 text-center text-muted-foreground">
                      Версий пока нет
                    </TableCell>
                  </TableRow>
                ) : (
                  versionsQuery.data?.items.map((version) => (
                    <TableRow key={version.id}>
                      <TableCell>
                        <Badge variant="outline">v{version.version}</Badge>
                        {version.version === versionsQuery.data?.current_version ? (
                          <span className="ml-2 text-xs text-muted-foreground">текущая</span>
                        ) : null}
                      </TableCell>
                      <TableCell className="text-xs">{version.operation ?? '—'}</TableCell>
                      <TableCell className="text-xs">
                        {version.actor_type ?? '—'}
                        {version.actor_id ? `: ${version.actor_id}` : ''}
                      </TableCell>
                      <TableCell className="text-xs">{formatDateTime(version.created_at)}</TableCell>
                      <TableCell className="text-right">
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={
                            rollback.isPending ||
                            version.version === versionsQuery.data?.current_version
                          }
                          onClick={() => rollback.mutate(version.version)}
                        >
                          Откатить
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog
        open={addOpen}
        onOpenChange={setAddOpen}
        title="Новое поле"
        description="Изменение попадёт в черновик схемы."
      >
        <FieldForm
          form={addForm}
          setForm={(next) => setAddForm(next)}
          modules={activeModules}
          lockKey={false}
          error={formError}
          pending={createDraft.isPending}
          submitLabel="Создать черновик"
          onSubmit={submitAdd}
          onCancel={() => setAddOpen(false)}
        />
      </Dialog>

      <Dialog
        open={editing !== null}
        onOpenChange={(open) => {
          if (!open) setEditing(null)
        }}
        title={`Поле «${editing?.label ?? ''}»`}
      >
        <FieldForm
          form={editForm}
          setForm={(next) => setEditForm(next)}
          modules={activeModules}
          lockKey
          error={formError}
          pending={createDraft.isPending}
          submitLabel="Создать черновик"
          onSubmit={submitEdit}
          onCancel={() => setEditing(null)}
        />
      </Dialog>

      <ConfirmDialog
        open={removing !== null}
        onOpenChange={(open) => {
          if (!open) setRemoving(null)
        }}
        title={`Удалить поле «${removing?.label ?? ''}»?`}
        description="Будет создан черновик. Деструктивное изменение потребует подтверждения при применении."
        confirmLabel="Создать черновик удаления"
        destructive
        pending={createDraft.isPending}
        onConfirm={removeField}
      />
    </div>
  )
}

interface FieldFormProps {
  form: FieldFormState
  setForm: (form: FieldFormState) => void
  modules: ModuleInfo[]
  lockKey: boolean
  error: string | null
  pending: boolean
  submitLabel: string
  onSubmit: (event: FormEvent<HTMLFormElement>) => void
  onCancel: () => void
}

function FieldForm({
  form,
  setForm,
  modules,
  lockKey,
  error,
  pending,
  submitLabel,
  onSubmit,
  onCancel,
}: FieldFormProps) {
  return (
    <form className="grid gap-3" onSubmit={onSubmit}>
      <div className="grid gap-1.5">
        <Label htmlFor="field-key">Ключ</Label>
        <Input
          id="field-key"
          required
          readOnly={lockKey}
          pattern="[a-z][a-z0-9_]*"
          value={form.key}
          onChange={(event) => setForm({ ...form, key: event.target.value })}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-label">Подпись</Label>
        <Input
          id="field-label"
          required
          value={form.label}
          onChange={(event) => setForm({ ...form, label: event.target.value })}
        />
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-type">Модуль поля</Label>
        <select
          id="field-type"
          required
          className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
          value={form.type}
          onChange={(event) => setForm({ ...form, type: event.target.value })}
        >
          {modules.map((module) => (
            <option key={module.name} value={module.name}>
              {module.title ?? module.name} ({module.name})
            </option>
          ))}
        </select>
        <p className="text-xs text-muted-foreground">
          Модуль определяет компонент ввода и схему значения.
        </p>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-order">Порядок</Label>
        <Input
          id="field-order"
          type="number"
          value={form.order}
          onChange={(event) => setForm({ ...form, order: event.target.value })}
        />
      </div>
      <div className="flex items-center gap-2">
        <Checkbox
          id="field-required"
          checked={form.required}
          onChange={(event) => setForm({ ...form, required: event.target.checked })}
        />
        <Label htmlFor="field-required">Обязательное поле</Label>
      </div>
      <div className="grid gap-1.5">
        <Label htmlFor="field-config">Конфигурация (JSON)</Label>
        <Textarea
          id="field-config"
          className="min-h-[120px] font-mono text-xs"
          value={form.config}
          onChange={(event) => setForm({ ...form, config: event.target.value })}
        />
      </div>
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      <div className="flex justify-end gap-2">
        <Button variant="outline" onClick={onCancel} disabled={pending}>
          Отмена
        </Button>
        <Button type="submit" disabled={pending}>
          {pending ? 'Создание…' : submitLabel}
        </Button>
      </div>
    </form>
  )
}
