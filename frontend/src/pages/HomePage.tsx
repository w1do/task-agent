import { Link } from '@tanstack/react-router'

import { useNavigation } from '@/api/hooks'
import { useAuth } from '@/auth/AuthProvider'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { useT } from '@/i18n'

export function HomePage() {
  const t = useT()
  const { actor, isSuperadmin } = useAuth()
  const navigation = useNavigation()

  return (
    <div className="space-y-6">
      <PageHeader
        title={t.home.title}
        description={
          actor?.display_name
            ? `${actor.display_name} (${actor.email ?? ''})`
            : (actor?.email ?? undefined)
        }
      />

      {navigation.error ? (
        <ErrorAlert error={navigation.error} title={t.home.loadNavigationError} />
      ) : null}

      {navigation.data?.warnings.map((warning, index) => (
        <Alert key={`${warning.code}-${index}`} variant="warning">
          <AlertTitle>{t.home.warningTitle}</AlertTitle>
          <AlertDescription>{warning.message}</AlertDescription>
        </Alert>
      ))}

      {navigation.isLoading ? <LoadingBlock label={t.home.loadingSections} /> : null}

      {navigation.data && navigation.data.sections.length === 0 ? (
        <Alert>
          <AlertTitle>{t.home.emptyTitle}</AlertTitle>
          <AlertDescription>
            {isSuperadmin ? t.home.emptySuperadmin : t.home.emptyUser}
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
                {section.description || t.home.fieldsCount(section.fields.length)}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">{t.home.code(section.slug)}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                {section.fields.map((field) => field.label).join(', ') || t.home.noFields}
              </p>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  )
}
