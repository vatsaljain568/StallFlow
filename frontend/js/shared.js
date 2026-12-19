// Screens both participant roles use.
import { api, auth } from './api.js'
import { h, btn, empty, run, words, when } from './ui.js'

export function updatesView(ctx, target) {
  return [h('h1', null, 'Updates'),
    ctx.notes.length ? ctx.notes.map((n) => h('div', { class: n.read_at ? 'flat stack' : 'note stack', style: 'gap:6px' },
      h('div', { class: 'small muted' }, `${words(n.kind)} · ${when(n.created_at)}`),
      h('div', null, n.payload?.message || words(n.kind)),
      h('div', { class: 'row' }, h('a', { class: 'btn sm', href: target(n) }, 'Open'), !n.read_at && btn('Mark read', (b) => run(() => api('POST', `${ctx.base}/notifications/${n.id}/read`), null, b), 'sm'))))
      : empty('Nothing yet')]
}

export function accountView(ctx, role) {
  return [h('h1', null, 'Account'),
    h('dl', { class: 'kv' }, h('dt', null, 'Signed in as'), h('dd', null, ctx.me.name), h('dt', null, 'Role'), h('dd', null, role), h('dt', null, 'Event'), h('dd', null, ctx.event.name), h('dt', null, 'Session ends'), h('dd', null, when(ctx.session.expires_at))),
    h('p', { class: 'muted' }, 'Your access comes from the organiser’s private invitation and works for this event only. Signing out clears it from this device; you will need a new link to come back.'),
    btn('Sign out', async (b) => { if (await run(() => api('POST', '/auth/logout'), 'Signed out', b)) { auth.csrf = null; location.hash = '#/invite' } }, 'danger wide')]
}
