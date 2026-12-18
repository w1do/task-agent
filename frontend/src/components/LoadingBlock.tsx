import { Spinner } from '@/components/ui/spinner'
import { useT } from '@/i18n'

export function LoadingBlock({ label }: { label?: string }) {
  const t = useT()
  return (
    <div className="flex items-center gap-3 py-8 text-sm text-muted-foreground">
      <Spinner />
      <span>{label ?? t.common.loading}</span>
    </div>
  )
}
