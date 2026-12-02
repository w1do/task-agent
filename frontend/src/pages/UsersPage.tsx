import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { usersApi } from '@/api'
import type { Collection, User } from '@/api'
import { useCollections, useUsers } from '@/api/hooks'
import { ErrorAlert } from '@/components/ErrorAlert'
import { LoadingBlock } from '@/components/LoadingBlock'
import { PageHeader } from '@/components/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { formatDateTime } from '@/lib/format'

interface PermissionChange {
  user: User
  collection: Collection
  canRead: boolean
  canWrite: boolean
  hadPermission: boolean
}

export function UsersPage() {
  const queryClient = useQueryClient()
  const users = useUsers()
  const collections = useCollections()

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [isSuperadmin, setIsSuperadmin] = useState(false)

  const createUser = useMutation({
    mutationFn: () =>
      usersApi.create({
        email: email.trim(),
        password,
        display_name: displayName.trim() || null,
        is_superadmin: isSuperadmin,
      }),
    onSuccess: async () => {
      setEmail('')
      setPassword('')
      setDisplayName('')
      setIsSuperadmin(false)
      await queryClient.invalidateQueries({ queryKey: ['users'] })
    },
  })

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

  const handleCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    createUser.mutate()
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Пользователи"
        description="Создание учётных записей и доступ к разделам. Супер-администраторы видят все разделы."
      />

      <Card>
        <CardHeader>
          <CardTitle>Новый пользователь</CardTitle>
          <CardDescription>Пароль не короче 8 символов.</CardDescription>
        </CardHeader>
        <CardContent>
          <form className="grid gap-3 sm:grid-cols-4" onSubmit={handleCreate}>
            <div className="grid gap-1.5">
              <Label htmlFor="user-email">Email</Label>
              <Input
                id="user-email"
                type="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="user-password">Пароль</Label>
              <Input
                id="user-password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor="user-name">Имя</Label>
              <Input
                id="user-name"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
              />
            </div>
            <div className="flex items-end gap-3">
              <div className="flex items-center gap-2 pb-2">
                <Checkbox
                  id="user-superadmin"
                  checked={isSuperadmin}
                  onChange={(event) => setIsSuperadmin(event.target.checked)}
                />
                <Label htmlFor="user-superadmin">Супер-админ</Label>
              </div>
              <Button type="submit" disabled={createUser.isPending}>
                {createUser.isPending ? 'Создание…' : 'Создать'}
              </Button>
            </div>
            {createUser.error ? (
              <div className="sm:col-span-4">
                <ErrorAlert error={createUser.error} title="Не удалось создать пользователя" />
              </div>
            ) : null}
          </form>
        </CardContent>
      </Card>

      {users.error ? <ErrorAlert error={users.error} title="Не удалось загрузить пользователей" /> : null}
      {collections.error ? <ErrorAlert error={collections.error} title="Не удалось загрузить разделы" /> : null}
      {permission.error ? <ErrorAlert error={permission.error} title="Не удалось изменить доступ" /> : null}

      {users.isLoading ? (
        <LoadingBlock />
      ) : (
        <div className="space-y-4">
          {users.data?.items.map((user) => (
            <Card key={user.id}>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-base">{user.email}</CardTitle>
                    <CardDescription>
                      {user.display_name ?? 'Без имени'} · создан {formatDateTime(user.created_at)}
                    </CardDescription>
                  </div>
                  <div className="flex items-center gap-2">
                    {user.is_superadmin ? <Badge variant="secondary">superadmin</Badge> : null}
                    {!user.is_active ? <Badge variant="destructive">отключён</Badge> : null}
                  </div>
                </div>
              </CardHeader>
              <CardContent>
                {user.is_superadmin ? (
                  <p className="text-sm text-muted-foreground">
                    Супер-администратор имеет полный доступ ко всем разделам и админке.
                  </p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b text-left text-xs uppercase tracking-wide text-muted-foreground">
                          <th className="py-2 pr-4 font-medium">Раздел</th>
                          <th className="px-4 py-2 font-medium">Чтение</th>
                          <th className="px-4 py-2 font-medium">Запись</th>
                        </tr>
                      </thead>
                      <tbody>
                        {collections.data?.items.map((collection) => {
                          const current = user.permissions.find(
                            (item) => item.slug === collection.slug,
                          )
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
                                  aria-label={`Чтение: ${collection.name} для ${user.email}`}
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
                                  aria-label={`Запись: ${collection.name} для ${user.email}`}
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
          ))}
        </div>
      )}
    </div>
  )
}
