import { api, auth } from './api.js'
import { h, btn, brand, form, toast, explain } from './ui.js'

const frame = (...content) => h('div', null,
  h('header', { class: 'top' }, brand('index.html')),
  h('div', { class: 'center' }, h('div', { class: 'card stack' }, content)))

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
  const local = ['localhost', '127.0.0.1'].includes(location.hostname)
  return frame(
    h('h1', null, 'Organiser sign in'),
    h('p', null, 'Organisers run their events from a StallFlow account. Vendors and volunteers need no account: they use the private link you send them.'),
    local && btn('Sign in on this computer', async (button) => {
      button.disabled = true
      const res = await fetch('/dev/login', { method: 'POST' }).catch(() => null)
      button.disabled = false
      if (!res?.ok) return toast('Local sign-in is not available. Start the site with frontend/serve.py, or paste a token below.', true)
      await enter((await res.json()).token)
    }, 'go wide'),
    form([['token', 'Or paste an access token', 'password', { full: true, required: true }]], 'Sign in', (v) => enter(v.token)),
    h('a', { href: 'index.html' }, 'Back to the home page'))
}

async function redeem(token) {
  auth.clear()
  const session = await api('POST', '/auth/invitations/exchange', { token })
  auth.csrf = session.csrf_token
  location.replace(`#/${session.actor_type === 'VENDOR' ? 'v' : 'h'}/home`)
}

export async function invite(ctx, token) {
  if (token) {
    // Take the one-time token out of the address bar before using it.
    history.replaceState(null, '', '#/invite')
    try { await redeem(token) } catch (error) { toast(explain(error), true) }
    if (auth.csrf) return null
  }
  return frame(
    h('h1', null, 'Open your invitation'),
    h('p', null, 'Your organiser sent you a private link. Opening it signs you in to that event only. If you have the code on its own, paste it here.'),
    form([['code', 'Invitation code or link', 'text', { full: true, required: true }]], 'Open invitation', (v) => redeem(v.code.split('/invite/').pop())),
    h('a', { href: '#/signin' }, 'I’m an organiser'))
}

export function access() {
  return frame(
    h('h1', null, 'Your session has ended'),
    h('p', null, 'Open your invitation link again, or ask the organiser for a new one.'),
    h('div', { class: 'row' }, h('a', { class: 'btn solid', href: '#/signin' }, 'Organiser sign in'), h('a', { class: 'btn', href: '#/invite' }, 'Open an invitation')))
}
