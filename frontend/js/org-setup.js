import { signOut } from './auth.js'
import { api, all } from './api.js'
import { h, btn, page, table, chip, stat, empty, form, ask, modal, run, toast, explain, words, when, time, day, month, rupees, toInput, icon, confirmed, avatar } from './ui.js'
import { planSvg } from './plan.js'
import { newZone, newVolunteer } from './quick.js'

export const CATEGORIES = ['FOOD', 'CRAFT', 'CLOTHING', 'DECOR', 'GAMES', 'BOOKS', 'OTHER']
export const VEHICLES = ['CAR', 'VAN', 'SMALL_TRUCK', 'LARGE_TRUCK', 'HAND_CARRY']
const STAGES = ['DRAFT', 'ONBOARDING', 'ALLOCATION_FINALIZED', 'SETUP_ACTIVE', 'OPEN', 'CLOSED']
// A small van drives along the stepper and parks at the current stage.
const van = (at) => {
  const svg = h('svg:svg', { viewBox: '0 0 24 12', 'shape-rendering': 'crispEdges', 'aria-hidden': 'true' })
  for (const [x, y, w, ht, fill] of [[0, 1, 15, 7, '#18234d'], [1, 2, 13, 5, '#fff'], [3, 3, 9, 2, '#f4a91f'], [15, 3, 6, 5, '#18234d'], [16, 4, 3, 2, '#9fc3ef'], [21, 5, 2, 3, '#18234d'], [3, 8, 3, 3, '#0f1736'], [16, 8, 3, 3, '#0f1736']])
    svg.append(h('svg:rect', { x, y, width: w, height: ht, fill }))
  return h('i', { class: 'van', style: `left:calc(${(at / STAGES.length) * 100}% - 12px)` }, svg)
}
export const stages = (stage) => h('div', { class: 'stages' }, van(STAGES.indexOf(stage)), STAGES.map((s, i) => h('span', { class: i < STAGES.indexOf(stage) ? 'done' : s === stage ? 'now' : '' }, words(s))))

// How long until a moment, in plain words.
export function until(iso) {
  const ms = new Date(iso) - Date.now(), m = Math.round(Math.abs(ms) / 60000)
  const span = m < 60 ? `${m} min` : m < 2880 ? `${Math.round(m / 60)} h` : `${Math.round(m / 1440)} days`
  return ms >= 0 ? `in ${span}` : `${span} ago`
}

export async function events(ctx) {
  const items = await all('/events')
  const list = h('div', { class: 'event-list' })
  const card = (e) => {
    const at = STAGES.indexOf(e.stage)
    return h('a', { class: 'card event-card', href: `#/o/e/${e.id}/overview` },
      h('div', { class: 'date-tile' }, h('span', null, month(e.setup_start_at)), h('b', null, day(e.setup_start_at))),
      h('div', { class: 'event-body' },
        h('div', { class: 'row', style: 'gap:8px' }, chip(e.stage), e.is_synthetic && h('span', { class: 'small muted' }, 'Synthetic demo event')),
        h('h2', null, e.name), h('div', { class: 'muted small' }, e.location),
        h('div', { class: 'mini-stages', 'aria-label': `Stage ${at + 1} of ${STAGES.length}` }, STAGES.map((_, i) => h('i', { class: i < at ? 'done' : i === at ? 'now' : '' })))),
      h('div', { class: 'event-when' },
        h('div', { class: 'small muted' }, e.stage === 'CLOSED' ? 'Closed' : new Date(e.opening_at) > Date.now() ? 'Gates open' : 'Opened'),
        h('b', null, e.stage === 'CLOSED' ? '—' : until(e.opening_at)),
        h('span', { class: 'go-arrow' }, icon('chevron'))))
  }
  const draw = (q) => list.replaceChildren(...(items.length
    ? items.filter((e) => e.name.toLowerCase().includes(q)).map(card)
    : [empty('No events yet', 'Create your first event to draw its venue and invite vendors.')]))
  draw('')
  return h('div', { class: 'stack' },
    page('Your events', `${items.length} event${items.length === 1 ? '' : 's'} you organise.`,
      h('input', { type: 'search', placeholder: 'Search by name', 'aria-label': 'Search events', 'data-filter': true, oninput: (e) => draw(e.target.value.toLowerCase()) }),
      h('a', { class: 'btn go', href: '#/o/new' }, icon('plus'), 'Create event')),
    list)
}

const eventFields = (e = {}, locked = false) => [
  ['name', 'Event name', 'text', { value: e.name, required: true }],
  ['location', 'Location', 'text', { value: e.location, required: true }],
  ['timezone', 'Time zone', 'text', { value: e.timezone || 'Asia/Kolkata', hint: 'An IANA name such as Asia/Kolkata.' }],
  ['arrival_buffer_min', 'Arrival buffer (minutes)', 'number', { value: e.arrival_buffer_min ?? 5, min: 0 }],
  ...(locked ? [] : [
    ['setup_start_at', 'Setup starts', 'datetime-local', { value: toInput(e.setup_start_at), required: true }],
    ['load_in_end_at', 'Load-in cutoff', 'datetime-local', { value: toInput(e.load_in_end_at), hint: 'No unloading after this.' }],
    ['opening_at', 'Gates open', 'datetime-local', { value: toInput(e.opening_at), required: true }]]),
  ['end_at', 'Event ends', 'datetime-local', { value: toInput(e.end_at), required: true }],
  ['fee', 'Standard stall fee (₹)', 'number', { value: (e.base_fee_paise ?? 500000) / 100, min: 0, hint: 'Simulated. No money is collected.' }],
]
const eventBody = ({ fee, ...v }) => ({ ...Object.fromEntries(Object.entries(v).filter(([, x]) => x !== null)), base_fee_paise: Math.round((fee || 0) * 100) })

export function createEvent(ctx) {
  return h('div', { class: 'stack' }, page('Create event', 'Times are entered in your computer’s time zone and stored in UTC.'),
    h('div', { class: 'card' }, form([...eventFields(), ['is_synthetic', 'This is a synthetic demo event (needed for benchmarks; cannot be changed later)', 'checkbox', { full: true }]], 'Create event', async (v) => {
      const event = await api('POST', '/events', eventBody(v))
      ctx.go(`#/o/e/${event.id}/venue`)
    }, h('a', { class: 'btn link', href: '#/o' }, 'Cancel'))))
}

export function editEvent(ctx) {
  const e = ctx.event
  const locked = !['DRAFT', 'ONBOARDING'].includes(e.stage)
  return h('div', { class: 'stack' }, page('Edit event', e.is_synthetic ? 'Synthetic demo event. This was set at creation.' : null),
    locked && h('div', { class: 'note' }, h('b', null, 'Deadlines are locked after allocation. '), 'To move the load-in cutoff or opening, record a deadline change under Disruptions so the plan is checked again.'),
    h('div', { class: 'card' }, form(eventFields(e, locked), 'Save changes', async (v) => {
      await api('PATCH', ctx.base, { ...eventBody(v), expected_revision: e.planning_revision })
      toast('Event saved')
      ctx.go(ctx.link('overview'))
    }, h('a', { class: 'btn link', href: ctx.link('overview') }, 'Cancel'))))
}

export function account(ctx) {
  return h('div', { class: 'stack', style: 'max-width:520px' }, page('Account'),
    h('dl', { class: 'kv' }, h('dt', null, 'Signed in as'), h('dd', null, ctx.me.name || 'Organiser (no name set)'), h('dt', null, 'Role'), h('dd', null, 'Organiser')),
    h('div', { class: 'card' }, form([['display_name', 'Display name', 'text', { value: ctx.me.name, required: true, full: true, hint: 'Shown to you only. Sign-in details are managed by your identity provider.' }]], 'Save', async (v) => {
      await run(() => api('PATCH', '/me', v), 'Name saved')
    })),
    h('a', { class: 'btn danger', href: '#/signin', onclick: signOut }, 'Sign out'))
}

export async function overview(ctx) {
  const e = ctx.event
  const at = STAGES.indexOf(e.stage)
  const [ops, reports, disruptions, venuePublished, vendors, volunteers] = await Promise.all([
    api('GET', `${ctx.base}/operations`), api('GET', `${ctx.base}/vendor-reports`), api('GET', `${ctx.base}/disruptions`),
    api('GET', `${ctx.base}/venue`).then(() => true, () => false),
    api('GET', `${ctx.base}/vendors`).then((r) => r.items, () => []), api('GET', `${ctx.base}/volunteers`).then((r) => r.items, () => [])])
  const move = (target) => (button) => run(() => api('POST', `${ctx.base}/transition`, { target_stage: target, expected_revision: e.planning_revision }), `Event is now ${words(target).toLowerCase()}`, button)
  const closeEvent = async (button) => {
    if (await confirmed('Close the event?', 'Closing ends every vendor and volunteer session. It cannot be reopened.', 'Close event', true)) move('CLOSED')(button)
  }
  const next = {
    DRAFT: ['flag', 'Start onboarding', 'Publish the venue first, then invite vendors.', btn('Start onboarding', move('ONBOARDING'), 'solid')],
    ONBOARDING: ['allocation', 'Allocate stalls', 'When vendors have confirmed their needs, match them to stalls.', h('a', { class: 'btn solid', href: ctx.link('allocation') }, 'Go to allocation')],
    ALLOCATION_FINALIZED: ['schedule', 'Start setup day', 'Create and publish the unloading plan, then start setup.', h('div', { class: 'row' }, h('a', { class: 'btn', href: ctx.link('schedule') }, 'Schedule'), btn('Start setup', move('SETUP_ACTIVE'), 'solid'))],
    SETUP_ACTIVE: ['live', 'Open to the public', 'Vendors who are not ready stay listed as exceptions.', btn('Open to the public', move('OPEN'), 'solid')],
    OPEN: ['flag', 'Close the event', 'Closing ends all vendor and volunteer sessions.', btn('Close event', closeEvent, 'danger')],
    CLOSED: ['analytics', 'Event closed', 'Compare the plan with what happened.', h('a', { class: 'btn solid', href: ctx.link('analytics') }, 'Analytics')],
  }[e.stage]
  const counts = ops.counts.vendors_by_status
  const n = (...keys) => keys.reduce((sum, k) => sum + (counts[k] || 0), 0)
  const total = Object.values(counts).reduce((a, b) => a + b, 0)
  const ready = n('READY')
  const attention = [
    ops.latest_job?.status === 'DONE' && ops.latest_job.proposal_id && ops.latest_job.proposal_id !== ops.published_schedule?.id && ['A new unloading plan is waiting for your approval.', 'schedule'],
    ops.latest_job?.status === 'FAILED' && ['The last planning run failed.', 'schedule'],
    reports.items.length && [`${reports.items.length} report(s) from vendors.`, 'live'],
  ].filter(Boolean)

  // Stage-aware checklist. Ticks come from the server's data, never from this page.
  const steps = [
    ['Draw and publish the venue', venuePublished, 'venue'],
    ['Invite vendors', vendors.length > 0, 'vendors'],
    ['Set up zones and volunteers', volunteers.length > 0, 'volunteers'],
    ['Start onboarding', at >= 1, 'overview'],
    ['Finalise stall allocation', at >= 2, 'allocation'],
    ['Publish the unloading plan', !!ops.published_schedule, 'schedule'],
    ['Start setup day', at >= 3, 'live'],
    ['Open to the public', at >= 4, 'live'],
    ['Close and review', at >= 5, 'analytics'],
  ]
  const nowStep = steps.findIndex((s) => !s[1])
  const checklist = h('ul', { class: 'checklist' }, steps.map(([text, done, to], i) => h('li', { class: done ? 'done' : i === nowStep ? 'now' : '' },
    h('span', { class: 'tick' }, done ? icon('check') : null), h('span', null, text), !done && to !== 'overview' && h('a', { href: ctx.link(to) }, 'Open'))))
  const doneCount = steps.filter((s) => s[1]).length

  const head = (title, to, label) => h('div', { class: 'section-title' }, h('h2', null, title), to && h('a', { href: ctx.link(to) }, label))
  return h('div', { class: 'stack' },
    page(e.name, `${e.location}. Opens ${when(e.opening_at)}.`, h('a', { class: 'btn', href: ctx.link('edit') }, 'Edit event')),
    h('div', { class: 'card' }, stages(e.stage)),
    h('div', { class: 'card next' }, h('span', { class: 'ico' }, icon(next[0])),
      h('div', null, h('div', { class: 'small muted' }, 'Next step'), h('h2', null, next[1]), h('p', { class: 'muted' }, next[2])), next[3]),
    h('div', { class: 'two dash' },
      h('div', { class: 'stack', style: 'gap:22px' },
        h('section', null, head('Vendors with a stall', 'live', 'Live setup'),
          h('div', { class: 'kpis' }, stat(total, 'Taking part'), stat(n('ALLOCATED', 'SCHEDULED'), 'Not arrived'), stat(n('WAITING', 'CALLED', 'UNLOADING', 'SETTING_UP'), 'On site, setting up'), stat(ready, 'Ready')),
          total > 0 && h('div', { class: 'row', style: 'margin-top:12px;flex-wrap:nowrap' },
            h('div', { class: 'meter', style: 'flex:1', role: 'progressbar', 'aria-valuemin': 0, 'aria-valuemax': total, 'aria-valuenow': ready, 'aria-label': 'Stalls ready' }, h('i', { style: `width:${Math.round((ready / total) * 100)}%` })),
            h('span', { class: 'small muted', style: 'white-space:nowrap' }, `${ready} of ${total} ready`))),
        h('section', null, head(ops.published_schedule ? `Unloading plan, version ${ops.published_schedule.number}` : 'Unloading plan', 'schedule', 'Open schedule'),
          ops.published_schedule
            ? h('div', { class: 'kpis', style: 'grid-template-columns:repeat(3,minmax(0,1fr))' }, stat(ops.forecast.on_time_count, 'Forecast ready by opening'), stat(ops.forecast.late_count, 'Forecast late'), stat(ops.forecast.unscheduled_count, 'Without a slot'))
            : empty('No plan published yet', 'Once stalls are allocated, create and publish the unloading plan.')),
        h('section', null, head('Recent changes', 'disruptions', 'All disruptions'),
          table(['When', 'What'], disruptions.items.slice(0, 6).map((d) => [when(d.created_at), words(d.type)]), 'No disruptions recorded'))),
      h('div', { class: 'stack', style: 'gap:22px' },
        h('section', null, head('Needs attention'),
          attention.length
            ? h('div', { class: 'attention' }, attention.map(([text, to]) => h('a', { class: 'note', href: ctx.link(to) }, icon('alert'), h('span', null, text))))
            : h('div', { class: 'note blue' }, icon('check'), h('span', null, 'Nothing needs your attention right now.'))),
        h('section', { class: 'card' }, h('div', { class: 'section-title' }, h('h3', null, 'Event checklist'), h('span', { class: 'small muted' }, `${doneCount} of ${steps.length}`)), checklist))))
}

// ── Vendors ──
const needs = (v) => [
  ['name', 'Business name', 'text', { value: v.name, required: true }],
  ['category', 'Category', 'select', { value: v.category || 'FOOD', choices: CATEGORIES }],
  ['contact_name', 'Contact name', 'text', { value: v.contact_name }],
  ['contact_phone', 'Contact phone', 'text', { value: v.contact_phone }],
  ['required_width_m', 'Stall width (m)', 'number', { value: v.required_width_m, step: '0.5', min: 0.5 }],
  ['required_length_m', 'Stall depth (m)', 'number', { value: v.required_length_m, step: '0.5', min: 0.5, hint: 'Either way round is fine.' }],
  ['requires_electricity', 'Electricity', 'select', { value: v.requires_electricity == null ? '' : String(v.requires_electricity), choices: [['', 'Not answered'], ['true', 'Needed'], ['false', 'Not needed']] }],
  ['requires_water', 'Water', 'select', { value: v.requires_water == null ? '' : String(v.requires_water), choices: [['', 'Not answered'], ['true', 'Needed'], ['false', 'Not needed']] }],
  ['vehicle_type', 'Vehicle', 'select', { value: v.vehicle_type || '', choices: [['', 'Not answered'], ...VEHICLES.map((x) => [x, words(x)])], hint: 'Hand carry still uses a loading bay.' }],
  ['eta_at', 'Expected arrival', 'datetime-local', { value: toInput(v.eta_at) }],
  ['unload_min', 'Unloading time (min)', 'number', { value: v.unload_min, min: 1 }],
  ['setup_min', 'Setup time (min)', 'number', { value: v.setup_min, min: 0, hint: 'From the bay to a ready stall.' }],
  ['helpers_required', 'Helpers needed to unload', 'number', { value: v.helpers_required, min: 0 }],
  ['notes', 'Notes', 'textarea', { value: v.notes, full: true }],
]
export const vendorFields = needs
export const vendorBody = (v, keep) => {
  const out = { ...v, notes: v.notes || '' }
  for (const k of ['requires_electricity', 'requires_water']) out[k] = out[k] == null ? null : out[k] === 'true'
  return keep ? Object.fromEntries(Object.entries(out).filter(([k]) => keep.includes(k))) : out
}

export async function inviteLink(ctx, type, id, name) {
  const made = await api('POST', `${ctx.base}/invitations`, { subject_type: type, subject_id: id })
  const link = `${location.origin}${location.pathname}#/invite/${made.token}`
  const input = h('input', { readonly: true, value: link, onfocus: (e) => e.target.select() })
  const message = `Hi ${name}, here is your link for ${ctx.event.name}. Open it on your phone. It works only once: ${link}`
  // Sharing is for phones, which have a share sheet; on a computer, copy the link.
  const phone = Boolean(navigator.share) && matchMedia('(pointer: coarse)').matches
  const share = () => navigator.share({ text: message }).catch((e) => { if (e.name !== 'AbortError') toast('Sharing did not work. Use Copy link instead.', true) })
  modal(`Invitation for ${name}`, h('p', null, 'This link is shown once and works once. Send it privately; make a new one if it is lost.'), input,
    h('div', { class: 'row' }, phone && btn('Share', share, 'go'), btn('Copy link', async () => { await navigator.clipboard.writeText(link); toast('Link copied') }, 'solid'), h('span', { class: 'muted small' }, `Expires ${when(made.expires_at)}`)))
}

export async function vendors(ctx) {
  const [items, allocations, invites, plan] = await Promise.all([all(`${ctx.base}/vendors`), api('GET', `${ctx.base}/allocations`), api('GET', `${ctx.base}/invitations`), api('GET', `${ctx.base}/schedules/published`)])
  const open = ['DRAFT', 'ONBOARDING'].includes(ctx.event.stage)
  const canInvite = !['DRAFT', 'CLOSED'].includes(ctx.event.stage)
  const stall = Object.fromEntries(allocations.items.filter((a) => a.status !== 'RELEASED').map((a) => [a.vendor_id, a.stall_code]))
  const slot = Object.fromEntries((plan.schedule?.assignments || []).map((a) => [a.vendor_id, a]))
  const q = { text: '', status: '' }
  const holder = h('div')
  const draw = () => holder.replaceChildren(table(['Vendor', 'Needs', 'Vehicle, arrival', 'Stall', 'Status', 'Plan'],
    items.filter((v) => v.name.toLowerCase().includes(q.text) && (!q.status || v.status === q.status)).map((v) => [
      h('div', { class: 'who' }, avatar(v.name), h('div', null, btn(v.name, () => detail(v), 'link'), h('div', { class: 'small muted', style: 'padding-left:6px' }, words(v.category)))),
      v.required_width_m ? `${v.required_width_m} × ${v.required_length_m} m${v.requires_electricity ? ', power' : ''}${v.requires_water ? ', water' : ''}` : chip('DRAFT', 'Incomplete'),
      h('div', null, words(v.vehicle_type), h('div', { class: 'small muted' }, when(v.eta_at))),
      stall[v.id] || '—', !open && v.status === 'CONFIRMED' ? h('div', null, chip('DECLINED', 'No stall'), h('div', { class: 'small muted' }, v.exclusion_reason || 'No compatible stall')) : chip(v.status),
      slot[v.id] ? chip(slot[v.id].validity === 'STALE' ? 'STALE' : slot[v.id].classification) : '—']), 'No vendors match'))

  function detail(v) {
    const act = (path, body, done) => async (button) => { if (await run(() => api('POST', `${ctx.base}/vendors/${v.id}/${path}`, body), done, button)) close() }
    const reason = (title, path, extra = {}) => () => { close(); ask(title, [['reason', 'Reason', 'text', { required: true, full: true }]], title, (x) => run(() => api('POST', `${ctx.base}/vendors/${v.id}/${path}`, { ...extra, ...x }), 'Done')) }
    const mine = invites.items.filter((i) => i.subject_id === v.id)
    const live = mine.find((i) => !i.revoked_at)
    const editable = open ? null : ['contact_name', 'contact_phone', 'notes']
    const close = modal(v.name,
      h('div', { class: 'row' }, !open && v.status === 'CONFIRMED' ? chip('DECLINED', 'No stall') : chip(v.status), stall[v.id] && h('span', null, `Stall ${stall[v.id]}`), v.exclusion_reason && h('span', { class: 'muted' }, v.exclusion_reason)),
      h('div', { class: 'row' },
        canInvite && btn(mine.length ? 'New invitation link' : 'Invitation link', () => { close(); run(() => inviteLink(ctx, 'VENDOR', v.id, v.name)) }, 'go'),
        live && btn('Revoke access', (b) => run(() => api('POST', `${ctx.base}/invitations/${live.id}/revoke`, { revoke_sessions: true }), 'Access revoked', b)),
        ['INVITED', 'DECLINED'].includes(v.status) && open && btn('Confirm for them', act('respond', { accepted: true }, 'Vendor confirmed')),
        v.status === 'INVITED' && btn('Mark declined', act('respond', { accepted: false }, 'Marked declined')),
        ['CONFIRMED', 'ALLOCATED', 'SCHEDULED', 'WAITING'].includes(v.status) && btn('Cancel participation', reason('Cancel participation', 'cancel'), 'danger'),
        ['ALLOCATED', 'SCHEDULED'].includes(v.status) && btn('Mark no-show', reason('Mark no-show', 'no-show'), 'danger'),
        v.status === 'NO_SHOW' && btn('Reinstate', reason('Reinstate', 'reinstate', { expected_revision: ctx.event.planning_revision }))),
      mine.length > 0 && h('p', { class: 'small muted' }, live ? (live.redeemed_at ? `Link opened ${when(live.redeemed_at)}` : 'Link not opened yet') : 'Link revoked'),
      ctx.event.stage !== 'CLOSED' && form(needs(v).filter(([k]) => !editable || editable.includes(k)), 'Save details', async (values) => {
        await api('PATCH', `${ctx.base}/vendors/${v.id}`, vendorBody(values, editable))
        close(); await run(async () => {}, 'Vendor saved')
      }))
  }

  const addVendor = () => ask('Add vendor', needs({}).slice(0, 2), 'Add vendor', (v) => run(() => api('POST', `${ctx.base}/vendors`, v), 'Vendor added'), 'Only name and category are needed; the vendor fills in the rest from their invitation.')

  function importCsv() {
    const out = h('div', { class: 'stack' })
    const input = h('input', { type: 'file', accept: '.csv,text/csv', 'aria-label': 'CSV file', class: 'sr-only' })
    const picked = h('span', { class: 'drop-name' }, 'No file chosen')
    const stepsRow = h('ol', { class: 'csv-steps' }, ['Choose a file', 'Check the preview', 'Import'].map((t, i) => h('li', { class: i === 0 ? 'now' : '' }, h('i', null, String(i + 1)), t)))
    const stepTo = (n) => [...stepsRow.children].forEach((li, i) => { li.className = i < n ? 'done' : i === n ? 'now' : '' })
    const choose = () => { picked.textContent = input.files[0]?.name || 'No file chosen'; drop.classList.toggle('has', !!input.files[0]); out.replaceChildren(); if (input.files[0]) { stepTo(1); send(false) } }
    input.addEventListener('change', choose)
    const drop = h('label', { class: 'drop', ondragover: (e) => { e.preventDefault(); drop.classList.add('over') }, ondragleave: () => drop.classList.remove('over'),
      ondrop: (e) => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) { input.files = e.dataTransfer.files; choose() } } },
    input, h('span', { class: 'drop-ic' }, icon('plus')), h('b', null, 'Drop a CSV here or click to choose'), picked)
    const send = async (commit) => {
      if (!input.files[0]) return toast('Choose a CSV file first', true)
      const data = new FormData()
      data.append('file', input.files[0]); data.append('commit', commit)
      try {
        const report = await api('POST', `${ctx.base}/vendors/import`, data, { idem: commit })
        if (commit) { close(); return run(async () => {}, `Imported ${report.created.length} vendor(s)`) }
        show(report)
      } catch (error) { if (error.details?.rows) show(error.details); else toast(explain(error), true) }
    }
    const show = (r) => out.replaceChildren(h('div', { class: 'stack' },
      h('div', { class: 'csv-sum' }, h('div', null, h('b', null, r.row_count), 'rows'), h('div', { class: 'ok' }, h('b', null, r.valid_count), 'ready'), h('div', { class: r.errors.length ? 'bad' : '' }, h('b', null, r.errors.length), 'problems')),
      r.errors.length > 0 && h('div', { class: 'note' }, 'Fix these rows in your spreadsheet, save it and choose the file again.'),
      r.errors.length ? table(['Row', 'Field', 'Problem'], r.errors.map((e) => [e.row, e.field, e.message])) : table(['Row', 'Name', 'Category'], r.rows.map((x) => [x.row, x.name, words(x.category)])),
      !r.errors.length && (stepTo(2), btn(`Import ${r.row_count} vendor(s)`, () => send(true), 'solid'))))
    const template = async () => {
      const blob = await api('GET', `${ctx.base}/vendors/import/template`, null, { raw: true })
      h('a', { href: URL.createObjectURL(blob), download: 'vendors-template.csv' }).click()
    }
    const close = modal('Import vendors from CSV', h('p', { class: 'muted' }, 'Nothing is created until you confirm the preview. All rows are imported together or not at all.'),
      stepsRow, drop, h('div', { class: 'row between' }, h('span', { class: 'small muted' }, 'Columns follow the template: name, category, contact and needs.'), btn('Download template', template, 'sm')), out)
  }

  draw()
  return h('div', { class: 'stack' },
    page('Vendors', `${items.length} vendor(s).`, open && btn('Import CSV', importCsv), open && btn('Add vendor', addVendor, 'solid')),
    !canInvite && h('div', { class: 'note blue' }, 'Invitation links become available once onboarding starts.'),
    h('div', { class: 'row' },
      h('input', { placeholder: 'Search vendors', 'aria-label': 'Search vendors', 'data-filter': true, oninput: (e) => { q.text = e.target.value.toLowerCase(); draw() } }),
      h('select', { 'aria-label': 'Status', 'data-filter': true, onchange: (e) => { q.status = e.target.value; draw() } }, h('option', { value: '' }, 'Any status'), [...new Set(items.map((v) => v.status))].map((s) => h('option', { value: s }, words(s))))),
    holder)
}

// ── Volunteers and zones ──
export async function volunteers(ctx) {
  const [people, zones, draft, ops] = await Promise.all([all(`${ctx.base}/volunteers`), api('GET', `${ctx.base}/zones`), api('GET', `${ctx.base}/venue/draft`).catch(() => null), api('GET', `${ctx.base}/operations`)])
  const name = Object.fromEntries(people.map((p) => [p.id, p.name]))
  const vendor = Object.fromEntries(ops.vendors.map((v) => [v.vendor_id, v.name]))
  const busy = (id) => { const o = ops.active_operations.find((x) => x.volunteer_ids.includes(id)); return o ? `Unloading ${vendor[o.vendor_id] || ''}` : ops.volunteers.find((v) => v.volunteer_id === id)?.busy ? 'On a task' : 'Free' }
  const pick = [['', 'Nobody'], ...people.map((p) => [p.id, p.name])]
  const zoneFields = (z = {}) => [['name', 'Zone name', 'text', { value: z.name, required: true, full: true }], ['primary_volunteer_id', 'Primary volunteer', 'select', { value: z.primary_volunteer_id || '', choices: pick, create: newVolunteer(ctx) }], ['general_volunteer_ids', 'General volunteers (any number)', 'many', { value: z.general_volunteer_ids || [], choices: people.map((p) => [p.id, p.name]), create: newVolunteer(ctx) }]]
  const person = (p = {}) => [
    ['name', 'Name', 'text', { value: p.name, required: true }],
    ['zone_id', 'Zone', 'select', { value: p.zone_id || '', choices: [['', 'No zone'], ...zones.items.map((z) => [z.id, z.name])], create: newZone(ctx) }],
    ['shift_start_at', 'Shift starts', 'datetime-local', { value: toInput(p.shift_start_at || ctx.event.setup_start_at), required: true }],
    ['shift_end_at', 'Shift ends', 'datetime-local', { value: toInput(p.shift_end_at || ctx.event.end_at), required: true }],
    ['contact_phone', 'Phone', 'text', { value: p.contact_phone }],
    ['share_contact', 'Volunteer agreed to share this number with vendors in their zone', 'checkbox', { value: p.share_contact, full: true }],
  ]
  const codes = (id) => (draft?.layout?.elements || []).filter((e) => e.kind === 'STALL' && e.zone_id === id).map((e) => e.code).sort()
  const away = (p) => ask(`${p.name}: ${p.available === false ? 'available again' : 'report away'}`, [['reason', 'Reason', 'text', { full: true }]], 'Save', (v) => run(() => api('POST', `${ctx.base}/volunteers/${p.id}/availability`, { available: p.available === false, reason: v.reason }), 'Availability updated'))
  return h('div', { class: 'stack' },
    page('Volunteers and zones', 'Zones group stalls. Put a stall in a zone from the venue builder.',
      btn('Add zone', () => ask('Add zone', zoneFields(), 'Add zone', (v) => run(() => api('POST', `${ctx.base}/zones`, v), 'Zone added'))),
      btn('Add volunteer', () => ask('Add volunteer', person(), 'Add volunteer', (v) => run(() => api('POST', `${ctx.base}/volunteers`, v), 'Volunteer added')), 'solid')),
    h('h2', null, 'Zones'),
    zones.items.length ? h('div', { class: 'grid', style: 'grid-template-columns:repeat(auto-fit,minmax(220px,1fr))' }, zones.items.map((z) => h('div', { class: 'card stack' }, h('h3', null, z.name),
      h('div', { class: 'small muted' }, `${codes(z.id).length} stall(s): ${codes(z.id).join(', ') || 'none'}`),
      h('dl', { class: 'kv' }, h('dt', null, 'Primary'), h('dd', null, name[z.primary_volunteer_id] || '—'), h('dt', null, 'General'), h('dd', null, z.general_volunteer_ids.map((id) => name[id]).filter(Boolean).join(', ') || '—')),
      btn('Edit zone', () => ask('Edit zone', zoneFields(z), 'Save', (v) => run(() => api('PATCH', `${ctx.base}/zones/${z.id}`, v), 'Zone saved')), 'link')))) : empty('No zones yet'),
    h('h2', null, 'Volunteers'),
    table(['Name', 'Zone', 'Shift', 'Status', 'Now', 'Contact', ''], people.map((p) => [
      h('div', { class: 'who' }, avatar(p.name), h('b', null, p.name)), zones.items.find((z) => z.id === p.zone_id)?.name || '—',
      `${time(p.shift_start_at)} to ${time(p.shift_end_at)}`,
      chip(!p.active ? 'CLOSED' : p.available === false ? 'STALE' : 'AVAILABLE', !p.active ? 'Inactive' : p.available === false ? 'Away' : 'Available'),
      busy(p.id), p.contact_phone ? h('div', null, p.contact_phone, h('div', { class: 'small muted' }, p.share_contact ? 'Shared with zone vendors' : 'Private')) : '—',
      h('div', { class: 'row' }, btn('Edit', () => ask(`Edit ${p.name}`, [...person(p), ['active', 'Active', 'checkbox', { value: p.active }]], 'Save', (v) => run(() => api('PATCH', `${ctx.base}/volunteers/${p.id}`, v), 'Volunteer saved')), 'sm'),
        btn(p.available === false ? 'Back' : 'Report away', () => away(p), 'sm'),
        !['DRAFT', 'CLOSED'].includes(ctx.event.stage) && btn('Invite link', () => run(() => inviteLink(ctx, 'VOLUNTEER', p.id, p.name)), 'sm'))]), 'No volunteers yet'))
}

// ── Stall allocation ──
export async function allocation(ctx) {
  const [people, records, venue] = await Promise.all([all(`${ctx.base}/vendors`), api('GET', `${ctx.base}/allocations`), api('GET', `${ctx.base}/venue`).catch(() => null)])
  if (!venue) return h('div', { class: 'stack' }, page('Stall allocation'), empty('Publish the venue first', 'Stalls are matched against the published layout.'))
  const name = Object.fromEntries(people.map((v) => [v.id, v.name]))
  const stallEls = venue.elements.filter((e) => e.kind === 'STALL')
  const code = Object.fromEntries(stallEls.map((e) => [e.id, e.code]))
  const map = (taken) => planSvg(venue, { fill: (e) => (e.kind === 'STALL' ? (taken.has(e.id) ? '#ffd27a' : '#eef0f6') : null) })
  const active = records.items.filter((a) => a.status !== 'RELEASED')

  // Premium winners waiting to confirm. Finalising is blocked until each one confirms, is released or lapses.
  const confirmFor = (a, accepted) => (b) => run(() => api('POST', `${ctx.base}/allocations/${a.id}/confirm`, { accepted }), accepted ? 'Confirmed' : 'Released', b)
  const waiting = active.filter((a) => a.status === 'RESERVED' && a.source === 'PREMIUM')
  const reservations = waiting.length > 0 && h('div', { class: 'stack' }, h('h2', null, 'Premium winners yet to confirm'),
    table(['Vendor', 'Stall', 'Premium (simulated)', ''], waiting.map((a) => [name[a.vendor_id], a.stall_code, rupees(a.premium_paise), h('div', { class: 'row' }, btn('Confirm for them', confirmFor(a, true), 'sm solid'), btn('Release', confirmFor(a, false), 'sm'))])))

  if (ctx.event.stage !== 'ONBOARDING') {
    return h('div', { class: 'stack' },
      page('Stall allocation', ctx.event.stage === 'DRAFT' ? 'Start onboarding to allocate stalls.' : 'Allocation is final. Cancellations and no-shows release stalls one vendor at a time.'),
      h('div', { class: 'two' },
        table(['Vendor', 'Stall', 'Source', 'Status'], active.map((a) => [name[a.vendor_id], a.stall_code, words(a.source), chip(a.status)]), 'No stalls allocated'),
        map(new Set(active.map((a) => a.stall_id)))))
  }

  const pins = []
  const pinList = h('div', { class: 'row' })
  const result = h('div', { class: 'stack' })
  const confirmed = people.filter((v) => v.status === 'CONFIRMED')
  const vendorPick = h('select', { 'aria-label': 'Vendor', 'data-filter': true }, confirmed.map((v) => h('option', { value: v.id }, v.name)))
  const stallPick = h('select', { 'aria-label': 'Stall', 'data-filter': true }, stallEls.map((e) => h('option', { value: e.id }, `${e.code} (${words(e.properties.stall_class)})`)))
  const seed = h('input', { type: 'number', 'aria-label': 'Seed', placeholder: 'Seed (optional)', 'data-filter': true })
  const picture = h('div', null, map(new Set(active.map((a) => a.stall_id))))
  const drawPins = () => pinList.replaceChildren(...pins.map((p, i) => btn(`${name[p.vendor_id]} → ${code[p.stall_id]} ✕`, () => { pins.splice(i, 1); drawPins() }, 'sm')))
  const addPin = () => {
    const stall = stallEls.find((e) => e.id === stallPick.value)
    pins.push({ vendor_id: vendorPick.value, stall_id: stall.id, source: stall.properties.stall_class === 'RESERVED' ? 'RESERVED' : 'STANDARD' })
    drawPins()
  }
  const preview = async (button) => {
    button.disabled = true
    try {
      const candidate = await api('POST', `${ctx.base}/allocations/preview`, { expected_revision: ctx.event.planning_revision, seed: seed.value ? Number(seed.value) : null, pins })
      ctx.dirty = true
      picture.replaceChildren(map(new Set(candidate.assignments.map((a) => a.stall_id))))
      const reasons = candidate.unmatched.map((u) => [u.vendor_id, h('input', { 'aria-label': `Reason for ${name[u.vendor_id]}`, value: (u.reasons || [u.reason]).filter(Boolean).map(words).join(', ') || 'No compatible stall' })])
      result.replaceChildren(
        h('h2', null, `Preview: ${candidate.assignments.length} matched, ${candidate.unmatched.length} unmatched (seed ${candidate.seed})`),
        table(['Vendor', 'Stall', 'Source'], candidate.assignments.map((a) => [name[a.vendor_id], code[a.stall_id], words(a.source)]), 'Nobody matched'),
        reasons.length > 0 && table(['Left out', 'Reason the vendor will see'], reasons.map(([id, input]) => [name[id], input])),
        btn('Finalise allocation', async (b) => {
          if (!(await confirmed('Finalise the allocation?', 'It cannot be undone.', 'Finalise'))) return
          run(() => api('POST', `${ctx.base}/allocations/finalize`, { candidate_id: candidate.candidate_id, expected_revision: candidate.base_revision, excluded_vendors: reasons.map(([id, input]) => ({ vendor_id: id, reason: input.value })) }, { idem: true }), 'Allocation finalised', b)
        }, 'solid'))
    } catch (error) { toast(explain(error), true) } finally { button.disabled = false }
  }
  return h('div', { class: 'stack' },
    page('Stall allocation', `${confirmed.length} confirmed vendor(s). Matching fits as many vendors as possible; ties are broken by the seed so a run can be repeated.`),
    reservations,
    h('div', { class: 'two' },
      h('div', { class: 'card stack' }, h('h3', null, 'Pins'), h('p', { class: 'muted' }, 'Pin a vendor to a stall before matching. Reserved stalls are assigned only this way.'),
        h('div', { class: 'row' }, vendorPick, stallPick, btn('Pin', addPin)), pinList, h('div', { class: 'row' }, seed, btn('Preview matching', preview, 'solid'))),
      picture),
    result)
}

// ── Premium auction ──
export async function auction(ctx) {
  const data = await api('GET', `${ctx.base}/auction`)
  const post = (path, body, done) => (b) => run(() => api('POST', `${ctx.base}/auction/${path}`, body), done, b)
  const later = (hours) => new Date(Date.now() + hours * 3600000).toISOString()
  const rules = () => h('div', { class: 'card stack' }, h('h3', null, 'Bidding rules'), form([
    ['open_at', 'Bidding opens', 'datetime-local', { value: toInput(data.open_at || later(0)), required: true }],
    ['close_at', 'Bidding closes', 'datetime-local', { value: toInput(data.close_at || later(2)), required: true }],
    ['confirmation_deadline', 'Winners confirm by', 'datetime-local', { value: toInput(data.confirmation_deadline || later(4)), required: true }],
    ['inc', 'Minimum raise (₹)', 'number', { value: (data.min_increment_paise || 50000) / 100, min: 1, required: true }],
  ], 'Save rules', async ({ inc, ...v }) => { await run(() => api('PUT', `${ctx.base}/auction`, { ...v, min_increment_paise: Math.round(inc * 100) }), 'Rules saved') }))
  const head = page('Premium auction', 'Vendors bid for premium stalls on top of the standard fee. Amounts are simulated; no money is collected.')
  if (data.status === 'DISABLED') return h('div', { class: 'stack' }, head, h('div', { class: 'note blue' }, 'Mark stalls as Premium in the venue builder, publish the venue, then save the rules and open bidding during onboarding.'), rules())
  return h('div', { class: 'stack' }, head,
    h('div', { class: 'row' }, chip(data.status), h('span', null, `Closes ${when(data.close_at)} · confirm by ${when(data.confirmation_deadline)}`)),
    h('div', { class: 'row' },
      data.status === 'DRAFT' && btn('Open bidding', post('open', { expected_revision: ctx.event.planning_revision }, 'Bidding is open'), 'solid'),
      data.status === 'OPEN' && btn('Close and reserve winners', post('close', {}, 'Auction closed')),
      ['DRAFT', 'OPEN', 'CLOSED'].includes(data.status) && ctx.event.stage === 'ONBOARDING' && btn('Cancel auction', () => ask('Cancel auction', [['reason', 'Reason', 'text', { required: true, full: true }]], 'Cancel auction', (v) => run(() => api('POST', `${ctx.base}/auction/cancel`, v), 'Auction cancelled')), 'danger')),
    data.warnings?.includes('STANDARD_CAPACITY_SHORT') && h('div', { class: 'note' }, 'There are not enough compatible standard stalls for every confirmed vendor, so some would have to bid to get one. Add standard stalls before the venue is locked.'),
    h('div', { class: 'grid' }, stat(data.bid_count, 'bids'), stat(rupees(data.revenue.potential_paise), 'leading bids'), stat(rupees(data.revenue.reserved_paise), 'awaiting confirmation'), stat(rupees(data.revenue.confirmed_paise), 'confirmed (simulated)')),
    table(['Stall', 'Starting bid', 'Highest bid', 'Next bid at least'], data.stalls.map((s) => [s.code, rupees(s.min_bid_paise), rupees(s.highest_bid_paise), rupees(s.minimum_next_bid_paise)]), 'No premium stalls in the published venue'),
    ['DRAFT', 'CANCELLED'].includes(data.status) && ctx.event.stage === 'ONBOARDING' && rules())
}
