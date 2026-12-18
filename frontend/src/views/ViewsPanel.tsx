import { useState } from 'react'

import type { Field, View } from '@/api'
import { ConfirmDialog } from '@/components/ConfirmDialog'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { useT } from '@/i18n'
import { RenameViewDialog } from './RenameViewDialog'
import { ViewEditorDialog, type ViewEditorInitial, type ViewEditorPayload } from './ViewEditorDialog'
import { ViewRow } from './ViewRow'
import { useViewMutations } from './hooks'
import type { ViewState } from './viewConfig'
import { initialFromState, initialFromView } from './viewsPanelInitial'

export interface ViewsPanelProps {
  slug: string
  views: View[]
  activeViewId: number | null
  state: ViewState
  fields: Field[]
  onApply: (view: View) => void
  onSaved: (view: View) => void
}

interface EditorState {
  mode: 'create' | 'edit'
  view?: View
  initial: ViewEditorInitial
}

export function ViewsPanel({
  slug,
  views,
  activeViewId,
  state,
  fields,
  onApply,
  onSaved,
}: ViewsPanelProps) {
  const t = useT()
  const { createMutation, updateMutation, deleteMutation, defaultMutation } = useViewMutations(slug)
  const [editor, setEditor] = useState<EditorState | null>(null)
  const [renaming, setRenaming] = useState<View | null>(null)
  const [deleting, setDeleting] = useState<View | null>(null)
  const pending =
    createMutation.isPending ||
    updateMutation.isPending ||
    deleteMutation.isPending ||
    defaultMutation.isPending
  const error =
    createMutation.error ?? updateMutation.error ?? deleteMutation.error ?? defaultMutation.error

  const submitEditor = (payload: ViewEditorPayload) => {
    if (editor?.mode === 'edit' && editor.view) {
      updateMutation.mutate(
        {
          viewId: editor.view.id,
          payload: {
            name: payload.name,
            kind: payload.kind,
            config: payload.config,
            shared: payload.shared,
            is_default: payload.is_default,
          },
        },
        {
          onSuccess: (view) => {
            setEditor(null)
            onSaved(view)
          },
        },
      )
      return
    }
    createMutation.mutate(
      {
        name: payload.name,
        kind: payload.kind,
        config: payload.config,
        shared: payload.shared,
        is_default: payload.is_default,
      },
      {
        onSuccess: (view) => {
          setEditor(null)
          onSaved(view)
        },
      },
    )
  }

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 space-y-0">
        <CardTitle>{t.views.panelTitle}</CardTitle>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setEditor({ mode: 'create', initial: initialFromState(state) })}
          >
            {t.views.saveCurrent}
          </Button>
          <Button
            size="sm"
            onClick={() =>
              setEditor({ mode: 'create', initial: { ...initialFromState(state), name: '' } })
            }
          >
            {t.views.create}
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-2">
        {error ? <ErrorAlert error={error} title={t.views.saveError} /> : null}
        {views.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t.views.emptyList}</p>
        ) : (
          <ul className="grid gap-2">
            {views.map((view) => (
              <ViewRow
                key={view.id}
                view={view}
                active={view.id === activeViewId}
                pending={pending}
                onApply={() => onApply(view)}
                onEdit={() =>
                  setEditor({ mode: 'edit', view, initial: initialFromView(view) })
                }
                onRename={() => setRenaming(view)}
                onToggleShared={() =>
                  updateMutation.mutate({
                    viewId: view.id,
                    payload: { shared: !view.shared },
                  })
                }
                onMakeDefault={() => defaultMutation.mutate(view.id)}
                onDelete={() => setDeleting(view)}
              />
            ))}
          </ul>
        )}
      </CardContent>
      <ViewEditorDialog
        key={editor ? `${editor.mode}-${editor.view?.id ?? 'new'}-${editor.initial.name}` : 'closed'}
        open={editor !== null}
        onOpenChange={(open) => {
          if (!open) {
            setEditor(null)
          }
        }}
        fields={fields}
        initial={editor?.initial ?? initialFromState(state)}
        mode={editor?.mode ?? 'create'}
        pending={pending}
        error={error}
        onSubmit={submitEditor}
      />
      <RenameViewDialog
        key={renaming?.id ?? 'none'}
        view={renaming}
        pending={pending}
        onClose={() => setRenaming(null)}
        onSubmit={(name) => {
          if (!renaming) {
            return
          }
          updateMutation.mutate(
            { viewId: renaming.id, payload: { name } },
            { onSuccess: () => setRenaming(null) },
          )
        }}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open) {
            setDeleting(null)
          }
        }}
        title={t.views.deleteTitle}
        description={deleting ? t.views.deleteDescription(deleting.name) : undefined}
        confirmLabel={t.views.deleteConfirm}
        destructive
        pending={pending}
        onConfirm={() => {
          if (deleting) {
            deleteMutation.mutate(deleting.id, { onSuccess: () => setDeleting(null) })
          }
        }}
      />
    </Card>
  )
}
