// Every network call goes through here. Organisers use a bearer token; vendors and
// volunteers use the session cookie plus the CSRF header.
const store = sessionStorage

export const auth = {
  get token() { return store.getItem('sf_token') },
  set token(v) { v ? store.setItem('sf_token', v) : store.removeItem('sf_token') },
  get csrf() { return store.getItem('sf_csrf') },
  set csrf(v) { v ? store.setItem('sf_csrf', v) : store.removeItem('sf_csrf') },
  clear() { this.token = null; this.csrf = null },
}

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error?.message || `Request failed (${status})`)
    this.status = status
    this.code = body?.error?.code
    this.details = body?.error?.details
  }
}

export async function api(method, path, body, { idem = false, raw = false } = {}) {
  const headers = {}
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`
  else if (auth.csrf && method !== 'GET') headers['X-CSRF-Token'] = auth.csrf
  if (idem) headers['Idempotency-Key'] = crypto.randomUUID()
  const form = body instanceof FormData
  if (body && !form) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api/v1${path}`, {
    method, headers, body: form ? body : body ? JSON.stringify(body) : undefined,
  })
  if (raw && res.ok) return res.blob()
  const data = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) {
    const error = new ApiError(res.status, data)
    if (res.status === 401 && !path.startsWith('/auth/invitations')) {
      auth.clear()
      location.hash = '#/access'
    }
    throw error
  }
  return data
}

// Follows next_cursor so long lists are complete.
export async function all(path) {
  let out = [], cursor = null
  do {
    const join = path.includes('?') ? '&' : '?'
    const page = await api('GET', cursor ? `${path}${join}cursor=${encodeURIComponent(cursor)}` : path)
    out = out.concat(page.items)
    cursor = page.next_cursor
  } while (cursor)
  return out
}
