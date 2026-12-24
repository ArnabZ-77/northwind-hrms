import { useQuery } from '@tanstack/react-query'

import { ApiError, get } from '@/api/client'
import type { Me } from '@/api/types'

export function useMe() {
  return useQuery<Me | null>({
    queryKey: ['me'],
    queryFn: async () => {
      try {
        return await get<Me>('/api/auth/me')
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null
        throw e
      }
    },
    staleTime: 60_000,
    retry: (count, e) => !(e instanceof ApiError && e.status < 500) && count < 2,
  })
}

// Screens use these only to decide what to show. The server enforces every rule again.
export const isHR = (me?: Me | null) => me?.role === 'HR_ADMIN'
export const isManager = (me?: Me | null) => me?.role === 'MANAGER'
export const canApprove = (me?: Me | null) => isHR(me) || isManager(me)
