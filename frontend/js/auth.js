import { api, auth } from './api.js'
import { h, btn, brand, form, toast, explain, icon } from './ui.js'
import { lights } from './motion.js'
import { COGNITO } from './config.js'

// Cognito managed login: authorization code flow with PKCE, public client (no secret).
const cognitoReady = () => Boolean(COGNITO.domain && COGNITO.clientId)
const redirectUri = () => `${location.origin}/app.html`
const base64url = (bytes) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)))

async function startCognito() {
  const verifier = random(), state = random()
  sessionStorage.setItem('sf_pkce', JSON.stringify({ verifier, state }))
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier))
  location.assign(`${COGNITO.domain}/oauth2/authorize?${new URLSearchParams({
    response_type: 'code', client_id: COGNITO.clientId, redirect_uri: redirectUri(), scope: 'openid email',
    state, code_challenge: base64url(new Uint8Array(digest)), code_challenge_method: 'S256',
  })}`)
}

// Runs once on page load: handles the ?code= return from Cognito.
export async function finishCognito() {
  const query = new URLSearchParams(location.search)
  const code = query.get('code')
  if (!code && !query.get('error')) return
  const saved = JSON.parse(sessionStorage.getItem('sf_pkce') || 'null')
  sessionStorage.removeItem('sf_pkce')
  // Take the one-time code out of the address bar before using it.
  history.replaceState(null, '', `${location.pathname}#/signin`)
  const failed = (why) => toast(`Sign-in did not finish: ${why}`, true)
  if (!code) return failed(query.get('error_description') || 'it was cancelled. Press Sign in to try again.')
  if (!saved || query.get('state') !== saved.state) return failed('it was started in another tab. Press Sign in again in this one.')
  const res = await fetch(`${COGNITO.domain}/oauth2/token`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({
      grant_type: 'authorization_code', client_id: COGNITO.clientId, code,
      redirect_uri: redirectUri(), code_verifier: saved.verifier,
    }),
  }).catch(() => null)
  if (!res) return failed('the sign-in service could not be reached. Check your internet connection.')
  if (!res.ok) return failed('the sign-in code had expired. Press Sign in again.')
  const tokens = await res.json()
  await enter(tokens.access_token)
  if (!auth.token) return
  auth.refresh = tokens.refresh_token
  localStorage.setItem('sf_cognito', '1')
}

// Also ends the Cognito session, so the next person is not signed straight back in.
export function signOut(event) {
  const viaCognito = localStorage.getItem('sf_cognito')
  if (auth.refresh && cognitoReady()) {
    fetch(`${COGNITO.domain}/oauth2/revoke`, { method: 'POST', keepalive: true, body: new URLSearchParams({ token: auth.refresh, client_id: COGNITO.clientId }) }).catch(() => {})
  }
  auth.clear()
  localStorage.removeItem('sf_cognito')
  if (!viaCognito || !cognitoReady()) return
  event?.preventDefault()
  location.assign(`${COGNITO.domain}/logout?${new URLSearchParams({ client_id: COGNITO.clientId, logout_uri: redirectUri() })}`)
}

// Split screen: a night view of the ground on one side, the form on the other.
const POINTS = [['schedule', 'Plan who unloads where and when'], ['disruptions', 'Replan only what a closed bay breaks'], ['stall', 'Every vendor’s next step on their phone']]
const frame = (...content) => h('div', { class: 'auth' },
  h('aside', { class: 'auth-art' }, lights(26),
    brand('index.html'),
    h('div', { class: 'auth-copy' },
      h('h2', null, 'Every stall set up before the gates open.'),
      h('ul', null, POINTS.map(([ic, text], i) => h('li', { style: `--i:${i}` }, icon(ic), text)))),
    h('div', { class: 'auth-foot small' }, 'Event operations for festive markets')),
  h('main', { class: 'auth-main' }, h('div', { class: 'card stack auth-card' }, content)))

async function enter(token) {
  auth.clear()
  auth.token = token
  try {
    await api('GET', '/me')
    location.hash = '#/o'
  } catch (error) {
    auth.clear()
    toast(explain(error), true)
    location.hash = '#/signin'
  }
}

export async function signIn() {
  // Already signed in on this device: go straight to the events.
  if (auth.token) { location.replace('#/o'); return null }
  const local = ['localhost', '127.0.0.1'].includes(location.hostname)
  return frame(
    h('h1', null, 'Organiser sign in'),
    h('p', null, 'Organisers run their events from a StallFlow account. Vendors and volunteers need no account: they use the private link you send them.'),
    cognitoReady() && btn('Sign in or create an account', startCognito, 'solid wide'),
    local && btn('Sign in on this computer', async (button) => {
      button.disabled = true
      const res = await fetch('/dev/login', { method: 'POST' }).catch(() => null)
      button.disabled = false
      if (!res?.ok) return toast('Local sign-in is not available. Start the site with frontend/serve.py, or paste a token below.', true)
      await enter((await res.json()).token)
    }, 'go wide'),
    // For local testing only; organisers on a real site sign in with Cognito.
    local && form([['token', 'Or paste an access token', 'password', { full: true, required: true }]], 'Sign in', (v) => enter(v.token)),
    h('a', { href: 'index.html' }, 'Back to the home page'))
}

const openHome = (session) => location.replace(`#/${session.actor_type === 'VENDOR' ? 'v' : 'h'}/home`)

// The session cookie outlives the tab, but the CSRF key kept by the page does not.
// Ask the server for it again. Returns null when there is no live session.
export async function restoreSession() {
  // A link being opened right now replaces the cookie; asking before it lands returns the old key.
  await redeeming?.catch(() => {})
  const res = await fetch('/api/v1/auth/session')
  if (!res.ok) return null
  const session = await res.json()
  auth.csrf = session.csrf_token
  return session
}

let redeeming = null

async function redeem(token) {
  // Sign-in state is replaced only once the link is accepted, so a used link signs nobody out.
  redeeming = api('POST', '/auth/invitations/exchange', { token })
  const session = await redeeming.finally(() => { redeeming = null })
  auth.csrf = session.csrf_token
  openHome(session)
}

export async function invite(ctx, token) {
  let problem = null
  if (token) {
    // Take the one-time token out of the address bar before using it.
    history.replaceState(null, '', '#/invite')
    try { await redeem(token); return null } catch (error) { problem = explain(error) }
  }
  const session = await restoreSession()
  // A dead link must not drop the person into whoever else is signed in on this phone.
  if (session && !problem) { openHome(session); return null }
  return frame(
    h('h1', null, problem ? 'This link did not work' : 'Open your invitation'),
    problem && h('div', { class: 'note' }, problem),
    h('p', null, problem ? 'Ask your organiser for a new link, then open it on this phone.' : 'Your organiser sent you a private link. Opening it signs you in to that event only. If you have the code on its own, paste it here.'),
    form([['code', 'Invitation code or link', 'text', { full: true, required: true }]], 'Open invitation', (v) => redeem(v.code.split('/invite/').pop())),
    session && btn('Continue to the event already open on this device', () => openHome(session), 'wide'),
    h('a', { href: '#/signin' }, 'I’m an organiser'))
}

export function access() {
  return frame(
    h('h1', null, 'Your session has ended'),
    h('p', null, 'Open your invitation link again, or ask the organiser for a new one.'),
    h('div', { class: 'row' }, h('a', { class: 'btn solid', href: '#/signin' }, 'Organiser sign in'), h('a', { class: 'btn', href: '#/invite' }, 'Open an invitation')))
}
