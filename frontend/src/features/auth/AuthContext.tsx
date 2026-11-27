import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'

import { managementApi, type LoginGrant } from '../../services/managementApi'

/** localStorage key for the signed access token (independent of language). */
const TOKEN_KEY = 'app-auth-token'

type AuthStatus = 'loading' | 'anonymous' | 'authenticated'

interface AuthContextValue {
  status: AuthStatus
  grant: LoginGrant | null
  login: (account: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue>({
  status: 'loading',
  grant: null,
  login: async () => {},
  logout: () => {},
})

/**
 * Holds the authenticated session. The token lives in localStorage, so a page
 * refresh restores the session via /auth/me without storing any plaintext password.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const [grant, setGrant] = useState<LoginGrant | null>(null)
  const [status, setStatus] = useState<AuthStatus>('loading')

  useEffect(() => {
    const token = localStorage.getItem(TOKEN_KEY)
    if (!token) {
      setStatus('anonymous')
      return
    }
    managementApi
      .getMe(token)
      .then((data) => {
        setGrant(data)
        setStatus('authenticated')
      })
      .catch(() => {
        localStorage.removeItem(TOKEN_KEY)
        setGrant(null)
        setStatus('anonymous')
      })
  }, [])

  const login = useCallback(async (account: string, password: string) => {
    const data = await managementApi.login(account, password)
    localStorage.setItem(TOKEN_KEY, data.access_token)
    setGrant(data)
    setStatus('authenticated')
  }, [])

  const logout = useCallback(() => {
    localStorage.removeItem(TOKEN_KEY)
    setGrant(null)
    setStatus('anonymous')
  }, [])

  const value = useMemo(
    () => ({ status, grant, login, logout }),
    [status, grant, login, logout]
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  return useContext(AuthContext)
}
