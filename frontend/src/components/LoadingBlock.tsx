import { Spinner } from '@/components/ui/spinner'

export function LoadingBlock({ label = 'Загрузка…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-3 py-8 text-sm text-muted-foreground">
      <Spinner />
      <span>{label}</span>
    </div>
  )
}
