import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select } from '@/components/ui/select'
import { useT } from '@/i18n'

export interface RecordsPaginationProps {
  total: number
  limit: number
  offset: number
  onLimitChange: (limit: number) => void
  onPrev: () => void
  onNext: () => void
}

export function RecordsPagination({
  total,
  limit,
  offset,
  onLimitChange,
  onPrev,
  onNext,
}: RecordsPaginationProps) {
  const t = useT()
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <div className="text-muted-foreground">
        {total === 0
          ? t.section.noRecords
          : t.section.recordsRange(offset + 1, Math.min(offset + limit, total), total)}
      </div>
      <div className="flex items-center gap-2">
        <Label htmlFor="page-size">{t.section.pageSize}</Label>
        <Select
          id="page-size"
          value={String(limit)}
          onChange={(event) => onLimitChange(Number(event.target.value))}
          className="w-20"
        >
          {[10, 25, 50, 100].map((size) => (
            <option key={size} value={size}>
              {size}
            </option>
          ))}
        </Select>
        <Button variant="outline" size="sm" disabled={offset === 0} onClick={onPrev}>
          {t.section.prevPage}
        </Button>
        <Button
          variant="outline"
          size="sm"
          disabled={offset + limit >= total}
          onClick={onNext}
        >
          {t.section.nextPage}
        </Button>
      </div>
    </div>
  )
}
