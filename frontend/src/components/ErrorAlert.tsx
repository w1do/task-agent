import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { apiErrorCode, errorHint, errorMessage, isApiError } from '@/lib/errors'

export interface ErrorAlertProps {
  error: unknown
  title?: string
}

export function ErrorAlert({ error, title }: ErrorAlertProps) {
  if (!error) {
    return null
  }
  const code = apiErrorCode(error)
  const hint = errorHint(error)
  return (
    <Alert variant="destructive">
      <AlertTitle>{title ?? (code === 'FORBIDDEN' ? 'Доступ запрещён' : 'Ошибка')}</AlertTitle>
      <AlertDescription>
        <p>{errorMessage(error)}</p>
        {hint ? <p className="mt-1">{hint}</p> : null}
        {code ? <p className="mt-1 text-xs opacity-75">Код: {code}</p> : null}
        {isApiError(error) && hasDetails(error.details) ? (
          <details className="mt-2">
            <summary className="cursor-pointer text-xs">Детали</summary>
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
