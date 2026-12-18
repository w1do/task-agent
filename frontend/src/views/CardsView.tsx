import type { Field, RecordItem } from '@/api'
import { LoadingBlock } from '@/components/LoadingBlock'
import { Card } from '@/components/ui/card'
import { useT } from '@/i18n'
import { RecordCard } from './RecordCard'

export interface CardsViewProps {
  fields: Field[]
  records: RecordItem[]
  cardFields: string[]
  isLoading: boolean
  onEdit: (record: RecordItem) => void
}

export function CardsView({ fields, records, cardFields, isLoading, onEdit }: CardsViewProps) {
  const t = useT()
  const keys = cardFields.length > 0 ? cardFields : fields.map((field) => field.key)
  if (isLoading) {
    return <LoadingBlock label={t.records.loading} />
  }
  if (records.length === 0) {
    return <p className="text-sm text-muted-foreground">{t.views.cardsEmpty}</p>
  }
  return (
    <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
      {records.map((record) => (
        <Card key={record.id} className="overflow-hidden p-0">
          <button
            type="button"
            className="block w-full text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
            aria-label={`${t.views.openRecord} #${record.id}`}
            onClick={() => onEdit(record)}
          >
            <RecordCard record={record} fields={fields} fieldKeys={keys} />
          </button>
        </Card>
      ))}
    </div>
  )
}
