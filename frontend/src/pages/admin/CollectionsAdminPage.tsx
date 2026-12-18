import { useState, type FormEvent } from 'react'
import { useNavigate } from '@tanstack/react-router'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { draftsApi, schemaApi } from '@/api'
import type { DraftOperation } from '@/api'
import { useCollections } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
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
import { useT } from '@/i18n'
import { CollectionsTable } from './CollectionsTable'

export function CollectionsAdminPage() {
  const t = useT()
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
        title={t.admin.collections.title}
        description={t.admin.collections.description}
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t.admin.collections.newTitle}</CardTitle>
            <CardDescription>{t.admin.collections.newDescription}</CardDescription>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3" onSubmit={handleCreate}>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-slug">{t.admin.collections.slugLabel}</Label>
                <Input
                  id="collection-slug"
                  required
                  pattern="[a-z][a-z0-9-]*"
                  placeholder={t.admin.collections.slugPlaceholder}
                  value={slug}
                  onChange={(event) => setSlug(event.target.value)}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-name">{t.admin.collections.nameLabel}</Label>
                <Input
                  id="collection-name"
                  required
                  placeholder={t.admin.collections.namePlaceholder}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor="collection-description">
                  {t.admin.collections.descriptionLabel}
                </Label>
                <Textarea
                  id="collection-description"
                  value={description}
                  onChange={(event) => setDescription(event.target.value)}
                />
              </div>
              <Button type="submit" disabled={createDraft.isPending}>
                {createDraft.isPending
                  ? t.admin.collections.creatingDraft
                  : t.admin.collections.createDraft}
              </Button>
              {createDraft.error ? (
                <ErrorAlert error={createDraft.error} title={t.admin.collections.createError} />
              ) : null}
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{t.admin.collections.generateTitle}</CardTitle>
            <CardDescription>{t.admin.collections.generateDescription}</CardDescription>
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
                <Label htmlFor="schema-prompt">{t.admin.collections.promptLabel}</Label>
                <Textarea
                  id="schema-prompt"
                  required
                  className="min-h-[120px]"
                  placeholder={t.admin.collections.promptPlaceholder}
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                />
              </div>
              <Button
                type="submit"
                variant="secondary"
                disabled={generate.isPending || prompt.trim() === ''}
              >
                {generate.isPending
                  ? t.admin.collections.generating
                  : t.admin.collections.generateSubmit}
              </Button>
              {generate.error ? (
                <ErrorAlert error={generate.error} title={t.admin.collections.generateError} />
              ) : null}
            </form>
          </CardContent>
        </Card>
      </div>

      {collections.error ? (
        <ErrorAlert error={collections.error} title={t.admin.collections.loadError} />
      ) : null}
      {collections.isLoading ? (
        <LoadingBlock />
      ) : (
        <CollectionsTable collections={collections.data?.items ?? []} />
      )}
    </div>
  )
}
