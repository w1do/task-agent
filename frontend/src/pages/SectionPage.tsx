import { useMemo, useState } from 'react'

import type { Field, RecordItem } from '@/api'
import { useCollection, useNavigation } from '@/api/hooks'
import { useAuth } from '@/auth/AuthProvider'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { useT } from '@/i18n'
import { useSectionView } from '@/views/useSectionView'
import { ViewSwitcher } from '@/views/ViewSwitcher'
import { ViewsPanel } from '@/views/ViewsPanel'
import { DeleteRecordDialog } from './section/DeleteRecordDialog'
import { SectionViewBody } from './SectionViewBody'
import { RecordEditorDialog, type RecordEditorState } from './section/RecordEditorDialog'
import { RecordsToolbar } from './section/RecordsToolbar'
import { SectionHeader } from './section/SectionHeader'
import { resolveTableFields } from './section/sectionQuery'
import { useSectionMutations } from './section/useSectionMutations'
import { useSectionRecords } from './section/useSectionRecords'

export function SectionPage({ slug }: { slug: string }) {
  const t = useT()
  const { isSuperadmin } = useAuth()
  const collectionQuery = useCollection(slug)
  const navigationQuery = useNavigation()
  const section = navigationQuery.data?.sections.find((item) => item.slug === slug)
  const canWrite = section?.can_write === true
  const collection = collectionQuery.data
  const fields = useMemo<Field[]>(() => {
    const source = collection?.fields ?? section?.fields ?? []
    return [...source].sort((a, b) => a.order - b.order)
  }, [collection, section])
  const { state, views, viewsQuery, update, patch, applyView, setKind } = useSectionView(
    slug,
    fields,
    collection?.view?.kind ?? section?.view?.kind,
  )
  const tableFields = useMemo(
    () =>
      resolveTableFields(
        fields,
        state.columns.length > 0
          ? { columns: state.columns }
          : (collection?.view ?? section?.view),
      ),
    [fields, state.columns, collection?.view, section?.view],
  )
  const {
    state: queryState,
    recordsQuery,
    records,
    total,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
    searchInput,
    setSearchInput,
    filterDraft,
    setFilterDraft,
    applySearch,
    resetFilters,
    setSortKey,
    toggleSortDir,
    addFilter,
    removeFilter,
  } = useSectionRecords(slug, state, update, fields)
  const { createMutation, updateMutation, deleteMutation } = useSectionMutations(slug)
  const [editor, setEditor] = useState<RecordEditorState>(null)
  const [deleting, setDeleting] = useState<RecordItem | null>(null)
  const sortableKeys = ['id', 'created_at', 'updated_at', ...fields.map((field) => field.key)]
  const openEdit = (record: RecordItem) => setEditor({ mode: 'edit', record })

  return (
    <div className="space-y-4">
      <SectionHeader
        slug={slug}
        section={section}
        collection={collection}
        canWrite={canWrite}
        isSuperadmin={isSuperadmin}
        canCreate={fields.length > 0}
        onCreate={() => setEditor({ mode: 'create' })}
      />

      {collectionQuery.error ? (
        <ErrorAlert error={collectionQuery.error} title={t.section.collectionLoadError} />
      ) : null}
      {navigationQuery.data?.warnings.length ? (
        <Alert variant="warning">
          <AlertTitle>{t.section.navWarningsTitle}</AlertTitle>
          <AlertDescription>
            {navigationQuery.data.warnings.map((warning) => warning.message).join('; ')}
          </AlertDescription>
        </Alert>
      ) : null}
      {viewsQuery.error ? <ErrorAlert error={viewsQuery.error} title={t.views.listError} /> : null}

      <div className="space-y-2">
        <ViewSwitcher kind={state.kind} onChange={setKind} />
        <ViewsPanel
          slug={slug}
          views={views}
          activeViewId={state.viewId}
          state={state}
          fields={fields}
          onApply={applyView}
          onSaved={applyView}
        />
      </div>

      <RecordsToolbar
        fields={fields}
        sortableKeys={sortableKeys}
        state={queryState}
        searchInput={searchInput}
        setSearchInput={setSearchInput}
        applySearch={applySearch}
        resetFilters={resetFilters}
        setSortKey={setSortKey}
        toggleSortDir={toggleSortDir}
        filterDraft={filterDraft}
        setFilterDraft={setFilterDraft}
        addFilter={addFilter}
        removeFilter={removeFilter}
      />

      {recordsQuery.error ? (
        <ErrorAlert error={recordsQuery.error} title={t.records.listLoadError} />
      ) : null}
      {deleteMutation.error ? (
        <ErrorAlert error={deleteMutation.error} title={t.records.deleteError} />
      ) : null}

      <SectionViewBody
        slug={slug}
        fields={fields}
        state={state}
        tableFields={tableFields}
        records={records}
        total={total}
        isLoading={recordsQuery.isLoading}
        canWrite={canWrite}
        hasNextPage={hasNextPage}
        isFetchingNextPage={isFetchingNextPage}
        fetchNextPage={fetchNextPage}
        onModeChange={(mode) => patch({ mode })}
        onEdit={openEdit}
        onDelete={(record) => setDeleting(record)}
        onCreate={() => setEditor({ mode: 'create' })}
      />

      <RecordEditorDialog
        editor={editor}
        fields={fields}
        pending={createMutation.isPending || updateMutation.isPending}
        onClose={() => setEditor(null)}
        onSubmitCreate={async (values) => {
          await createMutation.mutateAsync(values)
          setEditor(null)
        }}
        onSubmitUpdate={async (recordId, values) => {
          await updateMutation.mutateAsync({ recordId, values })
          setEditor(null)
        }}
      />

      <DeleteRecordDialog
        record={deleting}
        pending={deleteMutation.isPending}
        onClose={() => setDeleting(null)}
        onConfirm={() => {
          if (deleting) {
            void deleteMutation
              .mutateAsync(deleting.id)
              .then(() => setDeleting(null))
              .catch(() => undefined)
          }
        }}
      />
    </div>
  )
}
