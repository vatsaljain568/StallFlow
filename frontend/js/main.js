import { api, auth } from './api.js'
import { h, btn, brand, onRefresh, setZone, explain, empty, words, when, icon, chip } from './ui.js'
import { signIn, invite, access, finishCognito, signOut, restoreSession } from './auth.js'
import { tour } from './tour.js'
import { lights, enter, crowd, spotlight, rings } from './motion.js'
import { palette } from './palette.js'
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
// The planning path, with the stage by which each step is finished.
const FLOW = [['venue', 'Venue', 1], ['vendors', 'Vendors', 2], ['volunteers', 'Volunteers', 2], ['allocation', 'Allocation', 2], ['schedule', 'Schedule', 3], ['live', 'Live day', 5]]
const STAGE_AT = ['DRAFT', 'ONBOARDING', 'ALLOCATION_FINALIZED', 'SETUP_ACTIVE', 'OPEN', 'CLOSED']
function flowBar(ctx, section) {
  if (!FLOW.some(([k]) => k === section)) return null
  const at = STAGE_AT.indexOf(ctx.event.stage)
  const firstOpen = FLOW.findIndex(([, , by]) => at < by)
  return h('nav', { class: 'flow', 'aria-label': 'Planning steps' }, FLOW.map(([k, l, by], i) => {
    const state = at >= by ? 'done' : i === firstOpen ? 'next' : ''
    return h('a', { href: ctx.link(k), class: `flow-step ${state}${k === section ? ' here' : ''}`, 'aria-current': k === section ? 'page' : null },
      h('i', null, state === 'done' ? icon('check') : String(i + 1)), h('span', null, l))
  }))
}
// Sidebar groups follow the order an event is run in.
const GROUPS = [['Plan', ['overview', 'venue', 'vendors', 'volunteers']], ['Allocate', ['allocation', 'auction', 'schedule']], ['Run the day', ['live', 'disruptions', 'assistance']], ['Review', ['analytics']]]
const ICON = { overview: 'overview', venue: 'venue', vendors: 'vendors', volunteers: 'volunteers', allocation: 'allocation', auction: 'auction', schedule: 'schedule', live: 'live', disruptions: 'disruptions', assistance: 'assistance', analytics: 'analytics', notifications: 'bell', account: 'account', edit: 'overview' }
const TITLES = { notifications: 'Notifications', edit: 'Edit event', account: 'Account' }

// Connection state, shared by every screen. Badges update in place, without a re-render.
const net = { ok: null, down: false, badges: new Set(), retry: null }
function liveBadge() {
  const el = h('span', { class: 'live', role: 'status' })
  net.badges.add(el)
  paintBadge(el)
  return el
}
function ago(t) {
  const s = Math.max(0, Math.round((Date.now() - t) / 1000))
  return s < 10 ? 'just now' : s < 60 ? `${s}s ago` : `${Math.round(s / 60)} min ago`
}
function paintBadge(el) {
  if (!el.isConnected && el.dataset.drawn) return net.badges.delete(el)
  el.dataset.drawn = '1'
  const stale = net.ok && Date.now() - net.ok > 45000
  el.className = `live${net.down ? ' down' : stale ? ' stale' : ''}`
  el.replaceChildren(h('i'), net.down ? 'Offline. Showing the last data received' : net.ok ? `Live · updated ${ago(net.ok)}` : 'Connecting…',
    ...(net.down && net.retry ? [btn('Retry', () => net.retry(), 'sm')] : []))
}
setInterval(() => net.badges.forEach(paintBadge), 5000)
const ORG_EXTRA = { notifications: ops.notifications, edit: setup.editEvent, account: setup.account }
const VENDOR = { home: vendor.home, needs: vendor.needs, venue: vendor.venue, stall: vendor.stall, schedule: vendor.schedule, arrival: vendor.arrival, bids: vendor.bids, help: vendor.help, requests: vendor.requests, updates: vendor.updates, account: vendor.account }
const HELPER = { home: helper.home, tasks: helper.tasks, task: helper.task, zone: helper.zone, updates: helper.updates, account: helper.account }

let poll, ticket = 0, paletteFor = null, lastEvent = null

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
    if (!keepScroll) enter(root)
    else rings()
    net.ok ??= Date.now()
    window.scrollTo(0, scroll)
  } catch (error) {
    if (mine !== ticket || error.status === 401) return
    root.replaceChildren(h('div', { class: 'center' }, h('div', { class: 'card stack' },
      h('h2', null, navigator.onLine === false ? 'You are offline' : 'Something went wrong'), h('p', null, navigator.onLine === false ? 'Check your connection, then try again. Nothing you saved was lost.' : explain(error)),
      h('div', { class: 'row' }, btn('Try again', () => render(), 'solid'), h('a', { class: 'btn', href: '#/o' }, 'My events')))))
  } finally {
    clearTimeout(slow)
    if (mine === ticket) document.documentElement.classList.remove('busy')
  }
}

// The account page sits outside any event, so say where to go back to.
const backLink = () => h('a', { class: 'btn sm back-link', href: lastEvent ? `#/o/e/${lastEvent.id}/overview` : '#/o' },
  icon('back'), lastEvent ? `Back to ${lastEvent.name} overview` : 'Back to my events')

async function organiser([first, eventId, section = 'overview', ...args]) {
  if (!auth.token) { location.hash = '#/signin'; return }
  const me = await api('GET', '/me')
  if (first !== 'e') {
    paletteFor = null
    const view = first === 'new' ? setup.createEvent : first === 'account' ? setup.account : setup.events
    stopPolling()
    return h('div', null,
      h('header', { class: 'top' }, brand('#/o'), h('a', { class: 'btn sm', href: '#/o/account' }, icon('account'), me.name || 'Account')),
      h('main', { class: 'main', style: 'margin:0 auto;max-width:1150px;padding-top:28px' }, first === 'account' && backLink(), await view(context({ me }))))
  }
  const event = await api('GET', `/events/${eventId}`)
  setZone(event.timezone)
  lastEvent = { id: eventId, name: event.name }
  const ctx = context({ me, event, eid: eventId, base: `/events/${eventId}`, link: (s) => `#/o/e/${eventId}/${s}`, args })
  const view = ORG.find((x) => x[0] === section)?.[2] || ORG_EXTRA[section] || setup.overview
  const content = await view(ctx)
  const unread = (await api('GET', `${ctx.base}/notifications`)).items.filter((n) => !n.read_at).length
  const item = (key, label, extra) => h('a', { class: 'nav', href: ctx.link(key), 'aria-current': key === section ? 'page' : null }, icon(ICON[key]), h('span', null, label), extra)
  const label = Object.fromEntries(ORG.map(([k, l]) => [k, l]))
  const scrim = h('div', { class: 'scrim', onclick: () => toggle(false) })
  const toggle = (open) => { side.classList.toggle('open', open); scrim.classList.toggle('open', open) }
  const side = h('nav', { class: 'side', 'aria-label': 'Event' },
    brand('#/o'),
    h('a', { class: 'ticket', href: ctx.link('overview') },
      chip(event.stage), h('div', { class: 'rz' }, event.name), h('div', { class: 'small' }, `Opens ${when(event.opening_at)}`)),
    GROUPS.map(([title, keys]) => [h('div', { class: 'nav-label' }, title), keys.map((k) => item(k, label[k]))]),
    h('div', { style: 'flex:1;min-height:16px' }),
    item('notifications', 'Notifications', unread ? h('span', { class: 'badge' }, unread) : null),
    h('a', { class: 'nav', href: '#/o' }, icon('back'), h('span', null, 'All events')),
    item('account', 'Account'),
    h('a', { class: 'nav', href: '#/signin', onclick: signOut }, icon('out'), h('span', null, 'Sign out')))
  side.addEventListener('click', (e) => { if (e.target.closest('a')) toggle(false) })
  const title = label[section] || TITLES[section] || 'Overview'
  paletteFor = { event, sections: [...ORG.map(([k, l]) => [l, ctx.link(k), ICON[k]]), ['Notifications', ctx.link('notifications'), 'bell'], ['Edit event', ctx.link('edit'), 'overview']] }
  const bar = h('div', { class: 'bar' },
    h('div', { class: 'row', style: 'gap:8px;flex-wrap:nowrap;min-width:0' },
      btn(icon('menu', 'Menu'), () => toggle(true), 'ghost sm icon-only menu-btn', { 'aria-label': 'Open menu' }),
      h('nav', { class: 'crumbs', 'aria-label': 'Breadcrumb' }, h('a', { href: '#/o' }, 'Events'), icon('chevron'),
        h('a', { href: ctx.link('overview') }, event.name), section !== 'overview' && [icon('chevron'), h('b', { 'aria-current': 'page' }, title)])),
    h('div', { class: 'row', style: 'gap:14px;flex-wrap:nowrap' },
      h('button', { type: 'button', class: 'jump', onclick: () => palette(paletteFor) }, icon('search'), h('span', null, 'Jump to…'), h('kbd', null, /Mac/.test(navigator.platform) ? '⌘K' : 'Ctrl K')),
      liveBadge()))
  startPolling(ctx)
  return watched(ctx, h('div', null, side, scrim, h('main', { class: 'main' }, bar, flowBar(ctx, section), content)))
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
  const tabs = kind === 'v'
    ? [['home', 'Home', 'home'], ['venue', 'Venue', 'venue'], ['stall', 'My stall', 'stall'], ['schedule', 'Schedule', 'schedule'], ['arrival', 'Arrival', 'truck']]
    : [['home', 'Home', 'home'], ['tasks', 'Tasks', 'tasks'], ['zone', 'My zone', 'pin'], ['account', 'Account', 'account']]
  startPolling(ctx)
  return watched(ctx, h('div', null,
    h('header', { class: 'phead' }, lights(14),
      h('div', { style: 'min-width:0' }, h('div', { class: 'event' }, event.name), h('div', { class: 'rz', style: 'font-size:18px' }, me.name), liveBadge()),
      h('a', { class: 'btn sm', href: `#/${kind}/updates`, 'aria-label': `Updates, ${unread} unread` }, icon('bell'), 'Updates', unread ? h('span', { class: 'badge' }, unread) : null)),
    h('main', { class: 'phone stack' }, content),
    h('nav', { class: 'tabs', 'aria-label': 'Sections' }, tabs.map(([k, label, ic]) => h('a', { href: `#/${kind}/${k}`, 'aria-current': k === section ? 'page' : null }, icon(ic), label)))))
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
        net.ok = Date.now(); net.down = false
        if (u.changed && !first) changed()
      }
    } catch { wait = 10; net.down = true }
    net.retry = () => { clearTimeout(state.timer); tick() }
    net.badges.forEach(paintBadge)
    if (poll === state) state.timer = setTimeout(tick, wait * 1000)
  }
  tick()
}

function changed() {
  if (current?.quiet?.()) return
  const busy = current?.dirty || current?.hold?.() || document.querySelector('dialog[open]') || /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName)
  if (!busy) return render(true)
  if (!document.querySelector('.pill')) {
    const pill = btn([icon('refresh'), 'New updates. Show them'], () => { pill.remove(); render(true) }, 'solid pill')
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
// Ctrl or ⌘ + K opens the palette on organiser pages.
window.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k' && /^#\/o/.test(location.hash) && auth.token) { e.preventDefault(); palette(paletteFor || {}) }
})
crowd()
spotlight()
await finishCognito()
render()
