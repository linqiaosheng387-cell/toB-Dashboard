import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  type ReactNode,
} from 'react'

import { useAuth } from '../auth/AuthContext'

interface PermissionContextValue {
  loaded: boolean
  allowedKeys: Set<string>
  can: (resourceKey: string) => boolean
}

const PermissionContext = createContext<PermissionContextValue>({
  loaded: false,
  allowedKeys: new Set<string>(),
  can: () => true,
})

/**
 * Exposes the permission set already loaded by AuthContext (login or /auth/me).
 * Before authentication finishes, access is allowed to avoid content flashing.
 */
export function PermissionProvider({ children }: { children: ReactNode }) {
  const { status, grant } = useAuth()
  const loaded = status === 'authenticated'

  const allowedKeys = useMemo(
    () => new Set(grant?.resource_keys ?? []),
    [grant]
  )

  const can = useCallback(
    (resourceKey: string) => !loaded || allowedKeys.has(resourceKey),
    [loaded, allowedKeys]
  )

  const value = useMemo(
    () => ({ loaded, allowedKeys, can }),
    [loaded, allowedKeys, can]
  )

  return (
    <PermissionContext.Provider value={value}>
      {children}
    </PermissionContext.Provider>
  )
}

export function usePermission(): PermissionContextValue {
  return useContext(PermissionContext)
}
