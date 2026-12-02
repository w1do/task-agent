import { Link } from '@tanstack/react-router'

import { useNavigation } from '@/api/hooks'
import { useAuth } from '@/auth/AuthProvider'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

export function HomePage() {
  const { actor, isSuperadmin } = useAuth()
  const navigation = useNavigation()

  return (
    <div className="space-y-6">
      <PageHeader
        title="Рабочий стол"
        description={
          actor?.display_name
            ? `${actor.display_name} (${actor.email ?? ''})`
            : (actor?.email ?? undefined)
        }
      />

      {navigation.error ? <ErrorAlert error={navigation.error} title="Не удалось загрузить навигацию" /> : null}

      {navigation.data?.warnings.map((warning, index) => (
        <Alert key={`${warning.code}-${index}`} variant="warning">
          <AlertTitle>Предупреждение навигации</AlertTitle>
          <AlertDescription>{warning.message}</AlertDescription>
        </Alert>
      ))}

      {navigation.isLoading ? <LoadingBlock label="Загрузка разделов…" /> : null}

      {navigation.data && navigation.data.sections.length === 0 ? (
        <Alert>
          <AlertTitle>Разделов пока нет</AlertTitle>
          <AlertDescription>
            {isSuperadmin
              ? 'Создайте коллекцию в разделе «Коллекции» или сгенерируйте её по текстовому запросу.'
              : 'Обратитесь к администратору за доступом к разделам.'}
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {navigation.data?.sections.map((section) => (
          <Card key={section.id}>
            <CardHeader>
              <div className="flex items-start justify-between gap-2">
                <CardTitle>
                  <Link
                    to="/c/$slug"
                    params={{ slug: section.slug }}
                    className="hover:text-primary hover:underline"
                  >
                    {section.name}
                  </Link>
                </CardTitle>
                <Badge variant="outline">v{section.schema_version}</Badge>
              </div>
              <CardDescription>
                {section.description || `Полей: ${section.fields.length}`}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">Код: {section.slug}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {section.fields.map((field) => field.label).join(', ') || 'Поля не заданы'}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
