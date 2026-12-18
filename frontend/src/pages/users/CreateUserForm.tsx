import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { usersApi } from '@/api'
import { ErrorAlert } from '@/components/ErrorAlert'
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
import { useT } from '@/i18n'

export function CreateUserForm() {
  const t = useT()
  const queryClient = useQueryClient()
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

  const handleCreate = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    createUser.mutate()
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t.admin.users.newTitle}</CardTitle>
        <CardDescription>{t.admin.users.passwordHint}</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="grid gap-3 sm:grid-cols-4" onSubmit={handleCreate}>
          <div className="grid gap-1.5">
            <Label htmlFor="user-email">{t.admin.users.email}</Label>
            <Input
              id="user-email"
              type="email"
              required
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </div>
          <div className="grid gap-1.5">
            <Label htmlFor="user-password">{t.admin.users.password}</Label>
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
            <Label htmlFor="user-name">{t.admin.users.name}</Label>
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
              <Label htmlFor="user-superadmin">{t.admin.users.superadmin}</Label>
            </div>
            <Button type="submit" disabled={createUser.isPending}>
              {createUser.isPending ? t.admin.users.creating : t.admin.users.create}
            </Button>
          </div>
          {createUser.error ? (
            <div className="sm:col-span-4">
              <ErrorAlert error={createUser.error} title={t.admin.users.createError} />
            </div>
          ) : null}
        </form>
      </CardContent>
    </Card>
  )
}
