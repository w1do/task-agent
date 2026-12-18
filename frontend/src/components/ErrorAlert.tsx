import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { useI18n } from '@/i18n'
import { apiErrorCode, errorHint, errorMessage, isApiError } from '@/lib/errors'

export interface ErrorAlertProps {
  error: unknown
  title?: string
}

export function ErrorAlert({ error, title }: ErrorAlertProps) {
  const { t, locale } = useI18n()
  if (!error) {
    return null
  }
  const code = apiErrorCode(error)
  const hint = errorHint(error, locale)
  return (
    <Alert variant="destructive">
      <AlertTitle>
        {title ?? (code === 'FORBIDDEN' ? t.errors.accessDenied : t.errors.error)}
      </AlertTitle>
      <AlertDescription>
        <p>{errorMessage(error, locale)}</p>
        {hint ? <p className="mt-1">{hint}</p> : null}
        {code ? (
          <p className="mt-1 text-xs opacity-75">
            {t.errors.code}: {code}
          </p>
        ) : null}
        {isApiError(error) && hasDetails(error.details) ? (
          <details className="mt-2">
            <summary className="cursor-pointer text-xs">{t.errors.details}</summary>
            <pre className="mt-1 max-h-48 overflow-auto whitespace-pre-wrap break-all text-xs">
              {JSON.stringify(error.details, null, 2)}
            </pre>
          </details>
        ) : null}
      </AlertDescription>
    </Alert>
  )
}

function hasDetails(details: unknown): boolean {
  if (details === null || details === undefined) return false
  if (typeof details === 'object') {
    return Object.keys(details as object).length > 0
  }
  return false
}
