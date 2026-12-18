import { useMutation, useQueryClient } from '@tanstack/react-query'

import { usersApi } from '@/api'
import type { Collection, User } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { useI18n } from '@/i18n'
import { formatDateTime } from '@/lib/format'

export interface PermissionChange {
  user: User
  collection: Collection
  canRead: boolean
  canWrite: boolean
  hadPermission: boolean
}

export function UserAccessCard({
  user,
  collections,
}: {
  user: User
  collections: Collection[]
}) {
  const { t, locale } = useI18n()
  const queryClient = useQueryClient()
  const permission = useMutation({
    mutationFn: async (change: PermissionChange): Promise<unknown> => {
      if (!change.canRead && !change.canWrite) {
        if (!change.hadPermission) {
          return null
        }
        return usersApi.revokePermission(change.user.id, change.collection.slug)
      }
      return usersApi.setPermission(
        change.user.id,
        change.collection.slug,
        change.canRead,
        change.canWrite,
      )
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['users'] })
      await queryClient.invalidateQueries({ queryKey: ['navigation'] })
    },
  })

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-sm">{user.email}</CardTitle>
            <CardDescription>
              {user.display_name ?? t.admin.users.noName} · {t.admin.users.created}{' '}
              {formatDateTime(user.created_at, locale)}
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            {user.is_superadmin ? (
              <Badge variant="secondary">{t.admin.users.badgeSuperadmin}</Badge>
            ) : null}
            {!user.is_active ? (
              <Badge variant="destructive">{t.admin.users.badgeDisabled}</Badge>
            ) : null}
          </div>
        </div>
      </CardHeader>
      <CardContent>
        {permission.error ? (
          <ErrorAlert error={permission.error} title={t.admin.users.permissionError} />
        ) : null}
        {user.is_superadmin ? (
          <p className="text-sm text-muted-foreground">{t.admin.users.superadminHint}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs uppercase tracking-wide text-muted-foreground">
                  <th className="py-2 pr-4 font-medium">{t.admin.users.tableSection}</th>
                  <th className="px-4 py-2 font-medium">{t.admin.users.tableRead}</th>
                  <th className="px-4 py-2 font-medium">{t.admin.users.tableWrite}</th>
                </tr>
              </thead>
              <tbody>
                {collections.map((collection) => {
                  const current = user.permissions.find((item) => item.slug === collection.slug)
                  const canRead = current?.can_read ?? false
                  const canWrite = current?.can_write ?? false
                  return (
                    <tr key={collection.id} className="border-b last:border-0">
                      <td className="py-2 pr-4">
                        {collection.name}
                        <span className="ml-2 font-mono text-xs text-muted-foreground">
                          {collection.slug}
                        </span>
                      </td>
                      <td className="px-4 py-2">
                        <Checkbox
                          aria-label={t.admin.users.readAria(collection.name, user.email)}
                          checked={canRead}
                          disabled={permission.isPending}
                          onChange={(event) => {
                            const nextRead = event.target.checked
                            permission.mutate({
                              user,
                              collection,
                              canRead: nextRead,
                              canWrite: nextRead ? canWrite : false,
                              hadPermission: Boolean(current),
                            })
                          }}
                        />
                      </td>
                      <td className="px-4 py-2">
                        <Checkbox
                          aria-label={t.admin.users.writeAria(collection.name, user.email)}
                          checked={canWrite}
                          disabled={permission.isPending}
                          onChange={(event) => {
                            const nextWrite = event.target.checked
                            permission.mutate({
                              user,
                              collection,
                              canRead: nextWrite ? true : canRead,
                              canWrite: nextWrite,
                              hadPermission: Boolean(current),
                            })
                          }}
                        />
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
