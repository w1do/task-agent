import { cn } from '@/lib/utils'
import { useT } from '@/i18n'

export function Spinner({ className }: { className?: string }) {
  const t = useT()
  return (
    <span
      role="status"
      aria-label={t.a11y.loading}
      className={cn(
        'inline-block h-5 w-5 animate-spin rounded-full border-2 border-muted-foreground border-t-transparent',
        className,
      )}
    />
  )
}
