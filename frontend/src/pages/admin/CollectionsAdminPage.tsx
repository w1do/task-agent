import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { draftsApi, schemaApi } from '@/api'
import type { DraftOperation } from '@/api'
import { useCollections } from '@/api/hooks'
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

export function CollectionsAdminPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const collections = useCollections()

  const [slug, setSlug] = useState('')
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [prompt, setPrompt] = useState('')

  const invalidate = async () => {
    await queryClient.invalidateQueries({ queryKey: ['drafts'] })
    await queryClient.invalidateQueries({ queryKey: ['collections'] })
    await queryClient.invalidateQueries({ queryKey: ['navigation'] })
  }

  const createDraft = useMutation({
    mutationFn: (operations: DraftOperation[]) => draftsApi.create({ operations }),
    onSuccess: async (draft) => {
      await invalidate()
      void navigate({ to: '/admin/drafts/$draftId', params: { draftId: String(draft.id) } })
    },
  })

  const generate = useMutation({
    mutationFn: () => schemaApi.generate(prompt.trim()),
    onSuccess: async (response) => {
      await invalidate()
      void navigate({
        to: '/admin/drafts/$draftId',
        params: { draftId: String(response.draft.id) },
      })
    },
  })

  const handleCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const operations: DraftOperation[] = [
      {
        op: 'create_collection',
        slug: slug.trim(),
        name: name.trim(),
        description: description.trim() || null,
        view: { kind: 'table' },
        fields: [],
      },
      { op: 'upsert_menu_item', label: name.trim(), collection: slug.trim() },
    ]
    createDraft.mutate(operations)
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Коллекции"
        description="Создание разделов и конструктор полей. Любое изменение сначала попадает в черновик."
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Новая коллекция</CardTitle>
            <CardDescription>
              Создаётся через черновик: коллекция и пункт меню. Поля добавите в конструкторе.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3" onSubmit={handleCreate}>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-slug">Код раздела (slug)</Label>
                <Input
                  id="collection-slug"
                  required
                  pattern="[a-z][a-z0-9-]*"
                  placeholder="deals"
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-name">Название</Label>
                <Input
                  id="collection-name"
                  required
                  placeholder="Сделки"
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-description">Описание</Label>
                <Textarea
                  id="collection-description"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                />
              </div>
              <Button type="submit" disabled={createDraft.isPending}>
                {createDraft.isPending ? 'Создание черновика…' : 'Создать черновик'}
              </Button>
              {createDraft.error ? (
                <ErrorAlert error={createDraft.error} title="Не удалось создать черновик" />
              ) : null}
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Генерация по тексту</CardTitle>
            <CardDescription>
              Опишите раздел словами — ядро соберёт черновик схемы для проверки.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <form
              className="grid gap-3"
              onSubmit={(event) => {
                event.preventDefault()
                generate.mutate()
              }}
            >
              <div className="grid gap-1.5">
                <Label htmlFor="schema-prompt">Описание раздела</Label>
                <Textarea
                  id="schema-prompt"
                  required
                  className="min-h-[120px]"
                  placeholder="Создай раздел «Заказы» с полями: телефон, сумма, статус: новый, в работе, готов"
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                />
              </div>
              <Button type="submit" variant="secondary" disabled={generate.isPending || prompt.trim() === ''}>
                {generate.isPending ? 'Генерация…' : 'Сгенерировать черновик'}
              </Button>
              {generate.error ? (
                <ErrorAlert error={generate.error} title="Не удалось сгенерировать схему" />
              ) : null}
            </form>
          </CardContent>
        </Card>
      </div>

      {collections.error ? <ErrorAlert error={collections.error} title="Не удалось загрузить коллекции" /> : null}
      {collections.isLoading ? (
        <LoadingBlock />
      ) : (
        <Card>
          <CardContent className="p-0">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Раздел</TableHead>
                  <TableHead>Slug</TableHead>
                  <TableHead>Полей</TableHead>
                  <TableHead>Версия</TableHead>
                  <TableHead>Обновлена</TableHead>
                  <TableHead />
                </TableRow>
              </TableHeader>
              <TableBody>
                {collections.data?.items.length === 0 ? (
                  <TableRow>
                    <TableCell colSpan={6} className="py-10 text-center text-muted-foreground">
                      Коллекций нет
                    </TableCell>
                  </TableRow>
                ) : (
                  collections.data?.items.map((collection) => (
                    <TableRow key={collection.id}>
                      <TableCell className="font-medium">{collection.name}</TableCell>
                      <TableCell className="font-mono text-xs">{collection.slug}</TableCell>
                      <TableCell>{collection.fields.length}</TableCell>
                      <TableCell>
                        <Badge variant="outline">v{collection.schema_version}</Badge>
                      </TableCell>
                      <TableCell className="text-xs">{formatDateTime(collection.updated_at)}</TableCell>
                      <TableCell className="text-right">
                        <Link
                          to="/admin/collections/$slug"
                          params={{ slug: collection.slug }}
                          className="text-sm text-primary hover:underline"
                        >
                          Конструктор и версии
                        </Link>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
