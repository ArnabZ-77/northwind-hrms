// Thin fetch wrapper. The session lives in an HttpOnly cookie, so the browser
// sends it automatically and no token ever touches JavaScript.

export class ApiError extends Error {
  status: number
  errors: { field: string; message: string }[]
  body: unknown
  constructor(status: number, message: string, errors: { field: string; message: string }[] = [], body: unknown = null) {
    super(message)
    this.status = status
    this.errors = errors
    this.body = body
  }
}

let onUnauthorized: (() => void) | null = null
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn
}

async function parse(res: Response) {
  const text = await res.text()
  if (!text) return null
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export async function api<T>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const { json, headers, ...rest } = init
  let res: Response
  try {
    res = await fetch(path, {
      credentials: 'same-origin',
      ...rest,
      headers: {
        Accept: 'application/json',
        ...(json !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...headers,
      },
      body: json !== undefined ? JSON.stringify(json) : rest.body,
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the server. If the live site was asleep, wait a minute and try again.')
  }
  const body = await parse(res)
  if (!res.ok) {
    const detail =
      body && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string'
        ? body.detail
        : `Request failed (${res.status})`
    const errors = body && typeof body === 'object' && 'errors' in body && Array.isArray(body.errors) ? body.errors : []
    if (res.status === 401 && !path.startsWith('/api/auth/login')) onUnauthorized?.()
    throw new ApiError(res.status, detail, errors, body)
  }
  return body as T
}

export const get = <T,>(path: string) => api<T>(path)
export const post = <T,>(path: string, json?: unknown) => api<T>(path, { method: 'POST', json: json ?? {} })
export const patch = <T,>(path: string, json: unknown) => api<T>(path, { method: 'PATCH', json })
export const put = <T,>(path: string, json: unknown) => api<T>(path, { method: 'PUT', json })
export const del = <T,>(path: string) => api<T>(path, { method: 'DELETE' })
export const upload = <T,>(path: string, form: FormData) => api<T>(path, { method: 'POST', body: form })

export function qs(params: Record<string, string | number | boolean | null | undefined>) {
  const p = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, String(v))
  const s = p.toString()
  return s ? `?${s}` : ''
}
