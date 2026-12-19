// Volunteer screens (phone first).
import { api, all } from './api.js'
import { h, btn, chip, empty, ask, run, words, time } from './ui.js'
import { scene3d } from './venue3d.js'
import { updatesView, accountView } from './shared.js'

const tasksOf = (ctx, state) => all(`${ctx.base}/volunteers/${ctx.id}/tasks${state ? `?state=${state}` : ''}`)
const title = (t) => (t.type === 'UNLOADING' ? `Unload ${t.vendor_name} at ${t.bay_code}` : `${words(t.category)} help for ${t.vendor_name}`)
// A released hold is a finished job, not something the volunteer lost.
const stateChip = (t) => (t.validity === 'STALE' ? chip('STALE') : t.state === 'RELEASED' ? chip('DONE', 'Finished') : chip(t.state))
const card = (t) => h('a', { class: 'card stack', style: 'text-decoration:none;gap:6px', href: `#/h/task/${t.task_id}` },
  h('div', { class: 'row between' }, h('h3', null, title(t)), stateChip(t)),
  h('div', { class: 'muted' }, t.start_at ? `${time(t.start_at)}${t.end_at ? ` to ${time(t.end_at)}` : ''} · stall ${t.stall_code || '—'}` : `Stall ${t.stall_code || '—'}`))

export async function home(ctx) {
  const [me, tasks, zones] = await Promise.all([api('GET', `${ctx.base}/volunteers/${ctx.id}`), tasksOf(ctx), api('GET', `${ctx.base}/zones`)])
  const zone = zones.items.find((z) => z.id === me.zone_id)
  const now = tasks.find((t) => ['RESERVED', 'ACTIVE'].includes(t.state))
  const away = () => ask(me.available === false ? 'I’m available again' : 'I’m not available', [['reason', 'Reason', 'text', { full: true }]], 'Save', (v) => run(() => api('POST', `${ctx.base}/volunteers/${ctx.id}/availability`, { available: me.available === false, reason: v.reason }), 'Saved'))
  return [h('div', { class: 'hero stack', style: 'gap:6px' }, h('div', { class: 'small', style: 'opacity:.75' }, zone?.name || 'No zone yet'), h('h2', null, `Hi ${me.name}`), h('div', null, `Shift ${time(me.shift_start_at)} to ${time(me.shift_end_at)}`), h('div', null, h('span', { class: 'chip' }, me.available === false ? 'Away' : 'Available'))),
    now ? h('div', { class: 'act stack' }, h('div', null, 'Doing now'), h('h2', null, title(now)), h('a', { class: 'btn solid', href: `#/h/task/${now.task_id}` }, 'Open task')) : empty('Nothing right now', tasks.length ? 'Your next tasks are below.' : 'New tasks appear here.'),
    tasks.filter((t) => t !== now).slice(0, 3).map(card),
    btn(me.available === false ? 'I’m available again' : 'I’m not available', away, 'wide'),
    h('p', { class: 'small muted' }, 'Saying you are away doesn’t end work you have started; the organiser reassigns it.')]
}

export async function tasks(ctx) {
  const state = ctx.args[0] || 'CURRENT'
  const items = await tasksOf(ctx, state)
  return [h('h1', null, 'My tasks'), h('div', { class: 'seg' }, ['CURRENT', 'UPCOMING', 'PAST', 'ALL'].map((s) => h('button', { type: 'button', 'aria-pressed': String(s === state), onclick: () => ctx.go(`#/h/tasks/${s}`) }, words(s)))),
    items.length ? items.map(card) : empty('No tasks here')]
}

export async function task(ctx) {
  const t = (await tasksOf(ctx, 'ALL')).find((x) => x.task_id === ctx.args[0])
  if (!t) return [h('h1', null, 'Task'), empty('This task is no longer on your list'), h('a', { class: 'btn', href: '#/h/tasks' }, 'Back to my tasks')]
  const request = t.assistance_request_id ? await api('GET', `${ctx.base}/assistance/${t.assistance_request_id}`).catch(() => null) : null
  const live = request && ['ASSIGNED', 'IN_PROGRESS'].includes(request.state) && ['RESERVED', 'ACTIVE'].includes(t.state)
  const send = (heading, path, key, done) => () => ask(heading, [[key, 'Message', 'textarea', { required: true, full: true }]], heading, (v) => run(() => api('POST', `${ctx.base}/assistance/${request.id}/${path}`, v, { idem: true }), done))
  return [h('a', { href: '#/h/tasks' }, 'Back to my tasks'), h('h1', null, title(t)),
    h('div', { class: 'card' }, h('dl', { class: 'kv' }, h('dt', null, 'Vendor'), h('dd', null, t.vendor_name), h('dt', null, 'Stall'), h('dd', null, t.stall_code || '—'), h('dt', null, t.type === 'UNLOADING' ? 'Loading bay' : 'Priority'), h('dd', null, t.type === 'UNLOADING' ? t.bay_code : words(t.priority)), h('dt', null, 'When'), h('dd', null, t.start_at ? time(t.start_at) : '—'), h('dt', null, 'State'), h('dd', null, t.state === 'RELEASED' ? (request && ['RESOLVED', 'CANCELLED'].includes(request.state) ? words(request.state) : 'Finished') : words(t.state)))),
    t.type === 'UNLOADING' ? h('p', null, 'Meet the vendor at the bay and help them unload. Staff confirm the start and finish; there is nothing to press here.') : h('p', null, t.description),
    request?.notes?.length > 0 && h('div', { class: 'flat' }, h('b', null, 'Notes'), request.notes.map((n) => h('div', null, `${time(n.created_at)} ${n.note}`))),
    live && h('div', { class: 'stack' }, request.state === 'ASSIGNED' && btn('I’ve started', (b) => run(() => api('POST', `${ctx.base}/assistance/${request.id}/start`, {}, { idem: true }), 'Marked in progress', b), 'go wide'),
      btn('Mark resolved', send('Mark resolved', 'resolve', 'resolution_note', 'Resolved'), 'solid wide'), btn('Add a note', send('Add a note', 'notes', 'note', 'Note added'), 'wide'),
      btn('I can’t complete this', send('I can’t complete this', 'unable', 'reason', 'The organiser has been told'), 'wide danger'))]
}

export async function zone(ctx) {
  const [me, zones, venue] = await Promise.all([api('GET', `${ctx.base}/volunteers/${ctx.id}`), api('GET', `${ctx.base}/zones`), api('GET', `${ctx.base}/venue`).catch(() => null)])
  const z = zones.items.find((x) => x.id === me.zone_id)
  if (!venue) return [h('h1', null, 'My zone'), empty('The venue is not published yet')]
  return [h('h1', null, z?.name || 'My zone'), h('p', { class: 'muted' }, z ? 'Stalls outside your zone are greyed out.' : 'You are not assigned to a zone.'),
    scene3d(venue, { zones: zones.items, zone: me.zone_id, colour: (e) => (me.zone_id && e.kind === 'STALL' && e.zone_id !== me.zone_id ? '#9b978c' : null) })]
}

export const updates = (ctx) => updatesView(ctx, () => '#/h/tasks')
export const account = (ctx) => accountView(ctx, 'Volunteer')
