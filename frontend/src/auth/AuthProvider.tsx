import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { authApi, setUnauthorizedHandler, tokenStore } from '@/api'
import type { CurrentActor, User } from '@/api'

interface AuthContextValue {
  token: string | null
  actor: CurrentActor | null
  isLoading: boolean
  isSuperadmin: boolean
  login: (email: string, password: string) => Promise<User>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

function actorFromUser(user: User): CurrentActor {
  return {
    actor_type: 'user',
    actor_id: user.email,
    is_superadmin: user.is_superadmin,
    user_id: user.id,
    email: user.email,
    display_name: user.display_name,
  }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [token, setToken] = useState<string | null>(() => tokenStore.get())

  useEffect(() => {
    setUnauthorizedHandler(() => {
      tokenStore.clear()
      setToken(null)
      queryClient.clear()
    })
    return () => setUnauthorizedHandler(null)
  }, [queryClient])

  const actorQuery = useQuery({
    queryKey: ['auth', 'me'],
    queryFn: authApi.me,
    enabled: Boolean(token),
    retry: false,
    staleTime: 5 * 60 * 1000,
  })

  const login = useCallback(
    async (email: string, password: string): Promise<User> => {
      const response = await authApi.login(email, password)
      tokenStore.set(response.access_token)
      setToken(response.access_token)
      queryClient.setQueryData(['auth', 'me'], actorFromUser(response.user))
      return response.user
    },
    [queryClient],
  )

  const logout = useCallback(() => {
    tokenStore.clear()
    setToken(null)
    queryClient.clear()
  }, [queryClient])

  const value = useMemo<AuthContextValue>(
    () => ({
      token,
      actor: actorQuery.data ?? null,
      isLoading: Boolean(token) && actorQuery.isLoading,
      isSuperadmin: actorQuery.data?.is_superadmin === true,
      login,
      logout,
    }),
    [token, actorQuery.data, actorQuery.isLoading, login, logout],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext)
  if (context === null) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return context
}
