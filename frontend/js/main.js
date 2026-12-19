import { api, auth } from './api.js'
import { h, btn, brand, onRefresh, setZone, explain, empty, words, when } from './ui.js'
import { signIn, invite, access, finishCognito, signOut, restoreSession } from './auth.js'
import { tour } from './tour.js'
import * as setup from './org-setup.js'
import { venueView } from './org-venue.js'
import * as ops from './org-ops.js'
import * as vendor from './vendor.js'
import * as helper from './volunteer.js'

const root = document.getElementById('app')

const ORG = [
  ['overview', 'Overview', setup.overview], ['venue', 'Venue', venueView], ['vendors', 'Vendors', setup.vendors],
  ['volunteers', 'Volunteers & zones', setup.volunteers], ['allocation', 'Stall allocation', setup.allocation],
  ['auction', 'Premium auction', setup.auction], ['schedule', 'Schedule', ops.schedule], ['live', 'Live setup', ops.live],
  ['disruptions', 'Disruptions', ops.disruptions], ['assistance', 'Assistance', ops.assistance], ['analytics', 'Analytics', ops.analytics],
]
const ORG_EXTRA = { notifications: ops.notifications, edit: setup.editEvent, account: setup.account }
const VENDOR = { home: vendor.home, needs: vendor.needs, venue: vendor.venue, stall: vendor.stall, schedule: vendor.schedule, arrival: vendor.arrival, bids: vendor.bids, help: vendor.help, requests: vendor.requests, updates: vendor.updates, account: vendor.account }
const HELPER = { home: helper.home, tasks: helper.tasks, task: helper.task, zone: helper.zone, updates: helper.updates, account: helper.account }

let poll, ticket = 0

// ctx is what every screen receives. `hold` lets a screen refuse an automatic reload.
function context(extra) {
  return { api, go: (hash) => { location.hash = hash }, dirty: false, hold: null, ...extra }
}

async function render(keepScroll) {
  const mine = ++ticket
  const [section = '', ...rest] = location.hash.replace(/^#\/?/, '').split('/')
  const scroll = keepScroll ? window.scrollY : 0
  // Show the top bar only if opening a page takes a moment; background refreshes stay silent.
  const slow = keepScroll ? null : setTimeout(() => mine === ticket && document.documentElement.classList.add('busy'), 250)
  try {
    let shell
    if (section === 'signin') shell = await signIn(context())
    else if (section === 'invite') shell = await invite(context(), rest[0])
    else if (section === 'access') shell = access()
    else if (section === 'tour') shell = await tour(context())
    else if (section === 'o') shell = await organiser(rest)
    else if (section === 'v' || section === 'h') shell = await participant(section, rest)
    else { location.hash = auth.token ? '#/o' : '#/invite'; return }
    if (mine !== ticket || !shell) return
    root.querySelectorAll('[data-dispose]').forEach((el) => el.dispose?.())
    root.replaceChildren(shell)
    window.scrollTo(0, scroll)
  } catch (error) {
    if (mine !== ticket || error.status === 401) return
    root.replaceChildren(h('div', { class: 'center' }, h('div', { class: 'card stack' },
      h('h2', null, 'Something went wrong'), h('p', null, explain(error)),
      h('div', { class: 'row' }, btn('Try again', () => render(), 'solid'), h('a', { class: 'btn', href: '#/o' }, 'My events')))))
  } finally {
    clearTimeout(slow)
    if (mine === ticket) document.documentElement.classList.remove('busy')
  }
}

async function organiser([first, eventId, section = 'overview', ...args]) {
  if (!auth.token) { location.hash = '#/signin'; return }
  const me = await api('GET', '/me')
  if (first !== 'e') {
    const view = first === 'new' ? setup.createEvent : first === 'account' ? setup.account : setup.events
    stopPolling()
    return h('div', null,
      h('header', { class: 'top' }, brand('index.html'), h('a', { class: 'btn', style: 'color:var(--card);border-color:var(--card)', href: '#/o/account' }, me.name || 'Account')),
      h('main', { class: 'main', style: 'margin:0 auto;max-width:1150px' }, await view(context({ me }))))
  }
  const event = await api('GET', `/events/${eventId}`)
  setZone(event.timezone)
  const ctx = context({ me, event, eid: eventId, base: `/events/${eventId}`, link: (s) => `#/o/e/${eventId}/${s}`, args })
  const view = ORG.find((x) => x[0] === section)?.[2] || ORG_EXTRA[section] || setup.overview
  const content = await view(ctx)
  const unread = (await api('GET', `${ctx.base}/notifications`)).items.filter((n) => !n.read_at).length
  const item = (key, label, extra) => h('a', { class: 'nav', href: ctx.link(key), 'aria-current': key === section ? 'page' : null }, label, extra)
  const side = h('nav', { class: 'side', 'aria-label': 'Event' },
    h('div', { class: 'row between' }, brand('#/o'), btn('Menu', () => side.classList.toggle('open'), 'sm menu-btn')),
    h('div', { class: 'ticket' }, h('div', { class: 'small', style: 'color:var(--rust);font-weight:700' }, words(event.stage)), h('div', { class: 'rz', style: 'font-size:18px' }, event.name), h('div', { class: 'small muted' }, `Opens ${when(event.opening_at)}`)),
    ORG.map(([key, label]) => item(key, label)),
    h('div', { style: 'flex:1;min-height:16px' }),
    item('notifications', 'Notifications', unread ? h('span', { class: 'badge' }, unread) : null),
    h('a', { class: 'nav', href: '#/o' }, 'All events'),
    item('account', 'Account'),
    h('a', { class: 'nav', href: '#/signin', onclick: signOut }, 'Sign out'))
  startPolling(ctx)
  return watched(ctx, h('div', null, side, h('main', { class: 'main' }, content)))
}

async function participant(kind, [section = 'home', ...args]) {
  if (!auth.csrf && !(await restoreSession())) { location.hash = '#/invite'; return }
  const session = await api('GET', '/auth/session')
  const wanted = session.actor_type === 'VENDOR' ? 'v' : 'h'
  if (kind !== wanted) { location.hash = `#/${wanted}/home`; return }
  const base = `/events/${session.event_id}`
  const [event, me, notes] = await Promise.all([api('GET', base), api('GET', '/me'), api('GET', `${base}/notifications`)])
  setZone(event.timezone)
  const ctx = context({ session, event, me, base, eid: session.event_id, id: session.actor_id, args, notes: notes.items })
  const view = (kind === 'v' ? VENDOR : HELPER)[section] || (kind === 'v' ? vendor.home : helper.home)
  const content = await view(ctx)
  const unread = notes.items.filter((n) => !n.read_at).length
  const tabs = kind === 'v' ? [['home', 'Home'], ['venue', 'Venue'], ['stall', 'My stall'], ['schedule', 'Schedule'], ['arrival', 'Arrival']] : [['home', 'Home'], ['tasks', 'Tasks'], ['zone', 'My zone'], ['account', 'Account']]
  startPolling(ctx)
  return watched(ctx, h('div', null,
    h('header', { class: 'phead' },
      h('div', null, h('div', { class: 'small', style: 'color:var(--gold)' }, event.name), h('div', { class: 'rz', style: 'font-size:20px' }, me.name)),
      h('a', { class: 'btn sm', style: 'color:var(--card);border-color:var(--card)', href: `#/${kind}/updates`, 'aria-label': `Updates, ${unread} unread` }, 'Updates', unread ? h('span', { class: 'badge' }, unread) : null)),
    h('main', { class: 'phone stack' }, content),
    h('nav', { class: 'tabs' }, tabs.map(([k, label]) => h('a', { href: `#/${kind}/${k}`, 'aria-current': k === section ? 'page' : null }, label)))))
}

// Typing marks the screen dirty so a background update never wipes a half-filled form.
let current = null
function watched(ctx, el) {
  current = ctx
  el.addEventListener('input', (e) => { if (!e.target.closest('[data-filter]')) ctx.dirty = true })
  return el
}

function stopPolling() { clearTimeout(poll); poll = null; current = null }

function startPolling(ctx) {
  if (poll && poll.eid === ctx.eid) return
  clearTimeout(poll?.timer)
  const state = { eid: ctx.eid, cursor: null }
  poll = state
  const tick = async () => {
    if (poll !== state) return
    let wait = 5
    try {
      if (!document.hidden) {
        const u = await api('GET', `${ctx.base}/updates${state.cursor ? `?since=${encodeURIComponent(state.cursor)}` : ''}`)
        if (poll !== state) return // the person has moved on while this was in flight
        const first = !state.cursor
        state.cursor = u.cursor
        wait = u.poll_after_seconds || 5
        if (u.changed && !first) changed()
      }
    } catch { wait = 10 }
    if (poll === state) state.timer = setTimeout(tick, wait * 1000)
  }
  tick()
}

function changed() {
  if (current?.quiet?.()) return
  const busy = current?.dirty || current?.hold?.() || document.querySelector('dialog[open]') || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)
  if (!busy) return render(true)
  if (!document.querySelector('.pill')) {
    const pill = btn('New updates — refresh', () => { pill.remove(); render(true) }, 'go pill')
    document.body.append(pill)
  }
}

// The page is about to be fresh, so there is nothing left to offer.
onRefresh(() => { document.querySelector('.pill')?.remove(); return render(true) })
window.addEventListener('hashchange', () => {
  document.querySelectorAll('dialog,.pill').forEach((d) => d.remove())
  if (!/^#\/(o\/e|v|h)/.test(location.hash)) stopPolling()
  render()
})
await finishCognito()
render()
