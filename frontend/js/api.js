// Every network call goes through here. Organisers use a bearer token; vendors and
// volunteers use the session cookie plus the CSRF header.
import { COGNITO } from './config.js'
import { toast, reload } from './ui.js'

// An organiser stays signed in on this device until they sign out; a participant's key
// lasts as long as the tab, and the server's cookie brings it back.
const keep = localStorage, tab = sessionStorage
const put = (store, key, v) => (v ? store.setItem(key, v) : store.removeItem(key))

export const auth = {
  get token() { return keep.getItem('sf_token') },
  set token(v) { put(keep, 'sf_token', v) },
  get refresh() { return keep.getItem('sf_refresh') },
  set refresh(v) { put(keep, 'sf_refresh', v) },
  get csrf() { return tab.getItem('sf_csrf') },
  set csrf(v) { put(tab, 'sf_csrf', v) },
  clear() { this.token = null; this.refresh = null; this.csrf = null },
}

// Vendor and volunteer pages never send the organiser's token, even on the organiser's own computer.
const participantPage = () => /^#\/(v|h|invite)(\/|$)/.test(location.hash)

// Access tokens last about an hour; the refresh token gets a new one without signing in again.
let renewing = null
function renew() {
  renewing ||= (async () => {
    if (!auth.refresh || !COGNITO.domain) return false
    const res = await fetch(`${COGNITO.domain}/oauth2/token`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({ grant_type: 'refresh_token', client_id: COGNITO.clientId, refresh_token: auth.refresh }),
    }).catch(() => null)
    if (!res?.ok) return false
    auth.token = (await res.json()).access_token
    return true
  })().finally(() => { renewing = null })
  return renewing
}

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.error?.message || `Request failed (${status})`)
    this.status = status
    this.code = body?.error?.code
    this.details = body?.error?.details
  }
}

export async function api(method, path, body, { idem = false, raw = false, retried = false } = {}) {
  const headers = {}
  const bearer = !participantPage() && auth.token
  if (bearer) headers.Authorization = `Bearer ${auth.token}`
  else if (auth.csrf && method !== 'GET') headers['X-CSRF-Token'] = auth.csrf
  if (idem) headers['Idempotency-Key'] = crypto.randomUUID()
  const form = body instanceof FormData
  if (body && !form) headers['Content-Type'] = 'application/json'
  const res = await fetch(`/api/v1${path}`, {
    method, headers, body: form ? body : body ? JSON.stringify(body) : undefined,
  }).catch(() => { throw new ApiError(0, { error: { message: 'Could not reach StallFlow. Check your internet connection and try again.' } }) })
  if (res.status === 401 && bearer && !retried && await renew()) return api(method, path, body, { idem, raw, retried: true })
  if (raw && res.ok) return res.blob()
  const data = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) {
    const error = new ApiError(res.status, data)
    if (res.status === 401 && !path.startsWith('/auth/invitations')) {
      if (bearer) auth.clear()
      else auth.csrf = null
      location.hash = '#/access'
    }
    // The cookie is shared by every tab, so another private link may have replaced this session.
    if (res.status === 403 && !bearer && /CSRF/.test(error.message)) {
      const session = await fetch('/api/v1/auth/session').then((r) => (r.ok ? r.json() : null)).catch(() => null)
      if (session) {
        auth.csrf = session.csrf_token
        error.message = 'This device has since opened another private link. The page now shows who is signed in, so check the name and try again.'
        toast(error.message, true)
        setTimeout(reload, 0)
      }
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
