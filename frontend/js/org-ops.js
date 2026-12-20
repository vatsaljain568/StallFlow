// Live-day organiser screens: plan, gate, disruptions, help, analytics, notifications.
import { api, all } from './api.js'
import { h, btn, page, table, chip, stat, empty, form, ask, modal, run, toast, explain, fieldset, words, when, time, rupees, toInput, icon, avatar, ring, gauge, donut } from './ui.js'
import { planSvg } from './plan.js'
import { until } from './org-setup.js'
import { timeline } from './timeline.js'
import { scene3d } from './venue3d.js'

async function world(ctx) {
  const [ops, people, helpers, venue] = await Promise.all([api('GET', `${ctx.base}/operations`), all(`${ctx.base}/vendors`), all(`${ctx.base}/volunteers`), api('GET', `${ctx.base}/venue`).catch(() => null)])
  const vendorName = Object.fromEntries(people.map((v) => [v.id, v.name]))
  const helperName = Object.fromEntries(helpers.map((v) => [v.id, v.name]))
  const code = Object.fromEntries((venue?.elements || []).map((e) => [e.id, e.code]))
  const status = Object.fromEntries(people.map((v) => [v.id, v.status]))
  const names = (ids) => (ids?.length ? ids.map((i) => helperName[i]).join(', ') : '—')
  return { ops, people, helpers, venue, vendorName, helperName, code, status, names }
}

// ── Schedule ──
export async function schedule(ctx) {
  const [w, list, jobs] = await Promise.all([world(ctx), api('GET', `${ctx.base}/schedules`), api('GET', `${ctx.base}/schedule-jobs`)])
  const versions = list.items
  const published = versions.find((v) => v.status === 'PUBLISHED')
  const chosen = ctx.args[0] || versions.find((v) => v.status === 'PROPOSED' && v.base_revision === ctx.event.planning_revision)?.id || published?.id || versions[0]?.id
  const detail = chosen ? await api('GET', `${ctx.base}/schedules/${chosen}`) : null
  const pending = jobs.items.find((j) => ['QUEUED', 'RUNNING'].includes(j.status))
  const failed = jobs.items[0]?.status === 'FAILED' ? jobs.items[0] : null
  const stallOf = Object.fromEntries(w.ops.vendors.map((v) => [v.vendor_id, w.code[v.stall_id]]))
  const planning = ['ALLOCATION_FINALIZED', 'SETUP_ACTIVE'].includes(ctx.event.stage)
  const generate = (b) => run(() => api('POST', `${ctx.base}/schedules/generate`, { expected_revision: ctx.event.planning_revision, kind: published ? 'REPLAN' : 'INITIAL' }), 'Planning started. The proposal appears here when the solver finishes.', b)
  // A queued job needs a look every few seconds even if nothing else changes.
  if (pending) setTimeout(() => location.hash.includes('/schedule') && !document.querySelector('dialog[open]') && dispatchEvent(new HashChangeEvent('hashchange')), 3000)

  function edit(a) {
    const f = fieldset([
      ['bay_id', 'Bay', 'select', { value: a.bay_id || '', choices: w.ops.bays.map((b) => [b.bay_id, b.code]) }],
      ['unload_start_at', 'Unloading starts', 'datetime-local', { value: toInput(a.unload_start_at || ctx.event.setup_start_at), required: true }]])
    const boxes = w.helpers.map((p) => { const box = h('input', { type: 'checkbox', value: p.id }); box.checked = a.volunteer_ids.includes(p.id); return box })
    const close = modal(`Change slot: ${w.vendorName[a.vendor_id]}`, h('p', { class: 'muted' }, 'This makes a new proposal and checks it against the rules. Nothing changes until you publish it.'), h('div', { class: 'fields' }, f.nodes),
      h('div', { class: 'row' }, w.helpers.map((p, i) => h('label', { class: 'check' }, boxes[i], p.name))),
      btn('Create proposal', async (b) => {
        b.disabled = true
        try {
          const made = await api('POST', `${ctx.base}/schedules/manual-proposal`, { expected_revision: ctx.event.planning_revision, base_schedule_id: detail.id, changes: [{ vendor_id: a.vendor_id, ...f.read(), volunteer_ids: boxes.filter((x) => x.checked).map((x) => x.value) }] })
          close(); ctx.go(ctx.link(`schedule/${made.id || made.schedule_id}`))
        } catch (error) { toast(explain(error), true); b.disabled = false }
      }, 'solid'))
  }

  const publishable = detail?.status === 'PROPOSED' && detail.base_revision === ctx.event.planning_revision && !detail.publish_blockers?.length && !['INFEASIBLE', 'UNKNOWN', 'MODEL_INVALID'].includes(detail.solver_status)
  return h('div', { class: 'stack' },
    page('Schedule', 'Who unloads at which bay, when, with which helpers, and when each stall should be ready. A proposal changes nothing for vendors until you publish it.',
      planning && btn(published ? 'Request a new plan' : 'Create the unloading plan', generate, 'solid', pending ? { disabled: true } : {})),
    !planning && !versions.length && empty('No plan yet', 'Finalise stall allocation first.'),
    pending && h('div', { class: 'note blue' }, h('b', null, 'Planning… '), pending.cause_text || 'The solver is working out a plan.'),
    failed && h('div', { class: 'note' }, `The last planning run failed (${words(failed.error_code)}).`),
    versions.length > 0 && h('div', { class: 'seg' }, versions.map((v) => h('button', { type: 'button', 'aria-pressed': String(v.id === chosen), onclick: () => ctx.go(ctx.link(`schedule/${v.id}`)) }, `Version ${v.number} · ${words(v.status)}`))),
    detail && h('div', { class: 'stack' },
      h('div', { class: 'row between' },
        h('div', null, h('h2', null, `Version ${detail.number}`), h('p', { class: 'muted' }, `${detail.solver_status === 'OPTIMAL' ? 'Best possible plan found' : words(detail.solver_status)} · made from revision ${detail.base_revision}`)),
        detail.status === 'PROPOSED' && (publishable
          ? btn('Publish this plan', (b) => run(() => api('POST', `${ctx.base}/schedules/${detail.id}/publish`, { expected_revision: detail.base_revision }, { idem: true }), 'Published. Vendors and volunteers have been told.', b), 'go')
          : h('span', { class: 'note' }, detail.publish_blockers?.length ? 'Out of date: a bay or helper in this plan is now busy. Request a new plan.' : 'Out of date: the event changed after this was made. Request a new plan.'))),
      h('div', { class: 'grid' }, stat(detail.metrics.scheduled_count, 'scheduled'), stat(detail.metrics.on_time_count, 'forecast on time'), stat(detail.metrics.unassigned_count, 'without a slot'), detail.status === 'PROPOSED' && stat(detail.diff.length, 'changed from published')),
      detail.diff.length > 0 && h('div', { class: 'stack' }, h('h3', null, 'What changes, and why'), detail.diff.map((d) => h('div', { class: 'flat' }, h('b', null, w.vendorName[d.vendor_id]), h('div', null, d.explanation || words(d.reason))))),
      timeline(detail.assignments, { bays: w.ops.bays, vendorName: w.vendorName, stallOf, ops: w.status, opening: ctx.event.opening_at }),
      table(['Vendor', 'Stall', 'Bay', 'Arrive by', 'Unload', 'Helpers', 'Ready', 'Forecast', ''], detail.assignments.map((a) => [
        h('div', null, h('b', null, w.vendorName[a.vendor_id]), a.explanation && h('div', { class: 'small muted' }, a.explanation)),
        stallOf[a.vendor_id] || '—', w.ops.bays.find((b) => b.bay_id === a.bay_id)?.code || '—', time(a.recommended_arrival_at),
        a.unload_start_at ? `${time(a.unload_start_at)} to ${time(a.unload_end_at)}` : '—', w.names(a.volunteer_ids), time(a.estimated_ready_at),
        h('div', { class: 'stack', style: 'gap:4px' }, chip(a.validity === 'STALE' ? 'STALE' : a.classification, a.validity === 'STALE' ? 'Out of date' : null), a.acknowledged_at && h('span', { class: 'small muted' }, 'Seen by vendor')),
        planning && detail.status === 'PUBLISHED' && !['UNLOADING', 'SETTING_UP', 'READY'].includes(w.status[a.vendor_id]) ? btn('Change', () => edit(a), 'sm') : '']))))
}

// ── Live setup ──
export async function live(ctx) {
  const [w, reports] = await Promise.all([world(ctx), api('GET', `${ctx.base}/vendor-reports`)])
  const { ops } = w
  const act = (vendor, path, body, done) => (b) => run(() => api('POST', `${ctx.base}/vendors/${vendor}/${path}`, body, { idem: true }), done, b)
  const reason = (title, vendor, path) => () => ask(title, [['reason', 'Reason', 'text', { required: true, full: true }]], title, (v) => run(() => api('POST', `${ctx.base}/vendors/${vendor}/${path}`, v, { idem: true }), 'Recorded'))
  const eta = (v) => ask(`New arrival time: ${v.name}`, [['eta_at', 'Expected at', 'datetime-local', { required: true }], ['reason', 'Reason', 'text']], 'Save', (x) => run(() => api('POST', `${ctx.base}/vendors/${v.vendor_id}/eta`, x), 'Arrival time updated'))
  const correct = (v) => ask(`Correct recorded times: ${v.name}`, [['checked_in_at', 'Checked in', 'datetime-local'], ['unload_start_at', 'Unloading started', 'datetime-local'], ['unload_end_at', 'Unloading finished', 'datetime-local'], ['ready_at', 'Ready', 'datetime-local'], ['reason', 'Reason', 'text', { required: true, full: true }]], 'Save', (x) => run(() => api('POST', `${ctx.base}/vendors/${v.vendor_id}/corrections`, Object.fromEntries(Object.entries(x).filter(([, y]) => y)), { idem: true }), 'Times corrected'), 'Fill in only the times that were wrong.')
  const operation = (vendor) => ops.active_operations.find((o) => o.vendor_id === vendor)
  const bay = (id) => ops.bays.find((b) => b.bay_id === id)?.code || '—'

  const buttons = (v) => {
    const o = operation(v.vendor_id)
    if (['ALLOCATED', 'SCHEDULED'].includes(v.status)) return [btn('Check in', act(v.vendor_id, 'check-in', {}, `${v.name} checked in`), 'sm solid'), btn('New ETA', () => eta(v), 'sm'), btn('No-show', reason('Mark no-show', v.vendor_id, 'no-show'), 'sm')]
    if (v.status === 'WAITING') return [ctx.event.stage === 'SETUP_ACTIVE' && ops.published_schedule ? btn('Call to bay', act(v.vendor_id, 'call', { schedule_id: ops.published_schedule.id }, `${v.name} called to the bay`), 'sm go') : h('span', { class: 'small muted' }, 'Calls need a published plan and setup started')]
    if (v.status === 'CALLED' && o) return [btn('Start unloading', act(v.vendor_id, 'unloading/start', { operation_id: o.operation_id }, 'Unloading started'), 'sm solid'), btn('Call back', reason('Call back', v.vendor_id, 'retract-call'), 'sm')]
    if (v.status === 'UNLOADING' && o) return [btn('Unloading finished', act(v.vendor_id, 'unloading/finish', { operation_id: o.operation_id }, 'Bay released'), 'sm solid')]
    if (v.status === 'SETTING_UP') return [btn('Record ready', act(v.vendor_id, 'ready', {}, `${v.name} is ready`), 'sm solid')]
    return [btn('Correct times', () => correct(v), 'sm')]
  }
  // Minutes past the time they should have arrived, for vendors not yet on site.
  const late = (v) => {
    const due = v.assignment?.recommended_arrival_at
    if (!due || !['ALLOCATED', 'SCHEDULED'].includes(v.status) || !['SETUP_ACTIVE', 'ALLOCATION_FINALIZED'].includes(ctx.event.stage)) return 0
    const m = Math.floor((Date.now() - new Date(due)) / 60000)
    return m > 0 ? m : 0
  }
  const groups = [['Waiting on site', ['WAITING']], ['Called and unloading', ['CALLED', 'UNLOADING']], ['Setting up', ['SETTING_UP']], ['Not arrived', ['ALLOCATED', 'SCHEDULED']], ['Ready', ['READY']]]
  const rows = (states) => ops.vendors.filter((v) => states.includes(v.status)).sort((a, b) => String(a.assignment?.unload_start_at).localeCompare(String(b.assignment?.unload_start_at)))

  // Gate scan: paste the code, or use the camera where the browser can read QR codes.
  const code = h('input', { placeholder: 'Paste or type a check-in code', 'aria-label': 'Check-in code' })
  const scan = async (value) => { if (await run(() => api('POST', `${ctx.base}/check-in/scan`, { code: value.trim() }, { idem: true }), 'Checked in from the code')) code.value = '' }
  async function camera() {
    let stream
    const video = h('video', { autoplay: true, playsinline: true, style: 'width:100%' })
    try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }) } catch { return toast('The camera is not available. Paste the code instead.', true) }
    video.srcObject = stream
    const close = modal('Scan the vendor’s QR code', video)
    const reader = new BarcodeDetector({ formats: ['qr_code'] })
    const stop = () => stream.getTracks().forEach((t) => t.stop())
    const look = async () => {
      if (!video.isConnected) return stop()
      const found = await reader.detect(video).catch(() => [])
      if (found.length) { stop(); close(); return scan(found[0].rawValue) }
      setTimeout(look, 300)
    }
    look()
  }

  const view = ctx.args[0] || 'queue'
  const tabs = h('div', { class: 'seg' }, [['queue', 'Queue'], ['timeline', 'Timeline'], ['ground', 'Ground view']].map(([k, label]) => h('button', { type: 'button', 'aria-pressed': String(view === k), onclick: () => ctx.go(ctx.link(`live/${k}`)) }, label)))
  const stallStatus = Object.fromEntries(ops.vendors.map((v) => [v.stall_id, v.status]))
  const COLOUR = { READY: '#3fc595', SETTING_UP: '#f4a91f', UNLOADING: '#5b8ff0', CALLED: '#a9c1f5', WAITING: '#f08a9e' }
  let body
  if (view === 'timeline') body = timeline(ops.vendors.map((v) => v.assignment).filter(Boolean), { bays: ops.bays, vendorName: w.vendorName, stallOf: Object.fromEntries(ops.vendors.map((v) => [v.vendor_id, w.code[v.stall_id]])), ops: w.status, opening: ctx.event.opening_at })
  else if (view === 'ground') body = w.venue ? h('div', { class: 'stack' }, planSvg(w.venue, { fill: (e) => (e.kind === 'STALL' ? COLOUR[stallStatus[e.id]] || '#eef0f6' : null) }),
    h('div', { class: 'row small' }, Object.entries(COLOUR).map(([k, c]) => h('span', { class: 'row' }, h('span', { style: `width:14px;height:14px;background:${c}` }), words(k)))),
    scene3d(w.venue, { colour: (e) => COLOUR[stallStatus[e.id]] })) : empty('No published venue')
  else body = h('div', { class: 'stack' },
    h('div', { class: 'grid bays', style: 'grid-template-columns:repeat(auto-fit,minmax(200px,1fr))' }, ops.bays.map((b) => {
      const o = ops.active_operations.find((x) => x.bay_id === b.bay_id)
      const start = o && (o.actual_start_at || o.called_at)
      return h('div', { class: `card bay-card ${b.closed ? 'is-closed' : o ? 'is-busy' : 'is-free'}` },
        h('div', { class: 'row between' }, h('div', { class: 'bay-code' }, icon('truck'), h('h2', null, b.code)), chip(b.closed ? 'STALE' : o ? 'UNLOADING' : 'AVAILABLE', b.closed ? 'Closed' : o ? words(o.state === 'CALLED' ? 'CALLED' : 'UNLOADING') : 'Free')),
        b.closed && h('p', { class: 'small' }, b.closed_until_at ? `Closed until ${time(b.closed_until_at)}` : 'Closed until reopened'),
        o ? h('div', { class: 'row', style: 'flex-wrap:nowrap;gap:12px' }, start && ring(start, o.expected_end_at, `Due to finish ${time(o.expected_end_at)}`),
          h('div', null, h('b', null, w.vendorName[o.vendor_id]), h('div', { class: 'small muted' }, `Due ${time(o.expected_end_at)} · ${w.names(o.volunteer_ids) || 'no helpers'}`)))
          : !b.closed && h('p', { class: 'small muted' }, 'Ready for the next van'))
    })),
    groups.map(([title, states]) => h('div', { class: 'stack q-group', style: 'gap:8px' }, h('h2', null, title, h('span', { class: 'count' }, rows(states).length)),
      rows(states).map((v) => h('div', { class: `flat row between q-row${late(v) ? ' is-late' : ''}` },
        h('div', { class: 'row', style: 'flex-wrap:nowrap;gap:12px' }, avatar(v.name), h('div', null, h('b', null, v.name), h('div', { class: 'small muted' }, `Stall ${w.code[v.stall_id] || '—'}`))),
        h('div', { class: 'row' }, v.assignment?.unload_start_at ? h('span', null, `Bay ${bay(v.assignment.bay_id)} at ${time(v.assignment.unload_start_at)}`) : h('span', { class: 'muted' }, 'No slot'), late(v) ? h('span', { class: 'chip bad' }, `${late(v)} min late`) : v.assignment && chip(v.assignment.validity === 'STALE' ? 'STALE' : v.assignment.classification)),
        h('div', { class: 'row' }, buttons(v)))))))

  return h('div', { class: 'stack' },
    page('Live setup', `Load-in closes ${time(ctx.event.load_in_end_at)}. Gates open ${time(ctx.event.opening_at)}.`, tabs),
    mission(ctx, ops, rows(['WAITING']).length, ops.vendors.filter(late).length),
    ['ALLOCATION_FINALIZED', 'SETUP_ACTIVE'].includes(ctx.event.stage) && h('form', { class: 'flat row', onsubmit: (e) => { e.preventDefault(); code.value && scan(code.value) } }, h('b', null, 'Gate check-in by QR'), h('div', { style: 'flex:1;min-width:220px' }, code), h('button', { type: 'submit', class: 'btn solid' }, 'Check in'), 'BarcodeDetector' in window && btn('Scan with camera', camera)),
    body,
    reports.items.length > 0 && h('div', { class: 'stack' }, h('h2', null, 'Reports from vendors'), reports.items.map((r) => h('div', { class: 'note' }, h('b', null, r.vendor_name), ` · ${words(r.kind)} · ${when(r.created_at)}`, h('div', null, r.description)))))
}

// The live header: how close we are to opening, and what needs eyes now.
function mission(ctx, ops, waiting, lateCount) {
  const total = ops.vendors.length, ready = ops.counts.ready_count || 0
  const share = total ? ready / total : 0
  const busy = ops.bays.filter((b) => b.operation_id).length, closed = ops.bays.filter((b) => b.closed).length
  const big = (value, label, tone) => h('div', { class: `m-cell ${tone || ''}` }, h('b', null, value), h('span', null, label))
  const opensIn = new Date(ctx.event.opening_at) - Date.now()
  return h('section', { class: 'mission', 'aria-label': 'Setup at a glance' },
    h('div', { class: 'm-ready' },
      h('div', { class: 'row between' }, h('span', null, 'Stalls ready'), h('b', null, `${ready} of ${total}`)),
      h('div', { class: 'm-bar', role: 'progressbar', 'aria-valuenow': Math.round(share * 100), 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-label': 'Stalls ready' }, h('i', { style: `width:${share * 100}%` })),
      h('div', { class: 'small' }, opensIn > 0 ? `Gates open ${until(ctx.event.opening_at)}, at ${time(ctx.event.opening_at)}` : `Gates opened at ${time(ctx.event.opening_at)}`)),
    big(waiting, 'waiting on site', waiting ? 'warn' : ''),
    big(lateCount, 'running late', lateCount ? 'bad' : ''),
    big(`${busy}/${ops.bays.length - closed}`, closed ? `bays in use, ${closed} closed` : 'bays in use', closed ? 'bad' : ''),
    big(`${ops.volunteers.filter((v) => v.busy).length}/${ops.volunteers.length}`, 'volunteers busy'))
}

// ── Disruptions ──
const TYPES = { BAY_CLOSED: 'Close a bay', BAY_REOPENED: 'Reopen a bay', UNLOAD_OVERRUN: 'Unloading is overrunning', DEADLINE_CHANGED: 'Move cutoff or opening', REQUIREMENT_CORRECTION: 'Correct a vendor’s needs' }
export async function disruptions(ctx) {
  const [w, log] = await Promise.all([world(ctx), api('GET', `${ctx.base}/disruptions`)])
  const { ops } = w
  const type = ctx.args[0] || 'BAY_CLOSED'
  const bayChoices = ops.bays.filter((b) => (type === 'BAY_REOPENED' ? b.closed : !b.closed)).map((b) => [b.bay_id, b.code])
  const opChoices = ops.active_operations.filter((o) => o.state !== 'CALLED').map((o) => [o.operation_id, w.vendorName[o.vendor_id]])
  const spec = {
    BAY_CLOSED: [['target', 'Bay', 'select', { choices: bayChoices, required: true }], ['until_at', 'Closed until (leave empty if unknown)', 'datetime-local']],
    BAY_REOPENED: [['target', 'Bay', 'select', { choices: bayChoices, required: true }]],
    UNLOAD_OVERRUN: [['target', 'Vehicle unloading now', 'select', { choices: opChoices, required: true }], ['expected_end_at', 'Now expected to finish', 'datetime-local', { required: true }]],
    DEADLINE_CHANGED: [['setup_start_at', 'Setup starts', 'datetime-local', { value: toInput(ctx.event.setup_start_at) }], ['load_in_end_at', 'Load-in cutoff', 'datetime-local', { value: toInput(ctx.event.load_in_end_at) }], ['opening_at', 'Gates open', 'datetime-local', { value: toInput(ctx.event.opening_at) }]],
    REQUIREMENT_CORRECTION: [['target', 'Vendor', 'select', { choices: ops.vendors.map((v) => [v.vendor_id, v.name]), required: true }], ['unload_min', 'Unloading time (min)', 'number', { min: 1 }], ['setup_min', 'Setup time (min)', 'number', { min: 0 }], ['helpers_required', 'Helpers', 'number', { min: 0 }]],
  }[type]
  const record = async ({ target, ...details }) => {
    const res = await api('POST', `${ctx.base}/disruptions`, { type, target_id: type === 'DEADLINE_CHANGED' ? ctx.eid : target, details: type === 'BAY_CLOSED' ? details : Object.fromEntries(Object.entries(details).filter(([, v]) => v !== null)), expected_revision: ctx.event.planning_revision })
    await run(async () => {}, res.job_id ? `Recorded. ${res.affected_vendor_ids.length} vendor(s) affected; a new plan is being worked out.` : 'Recorded. The published plan still works.')
    if (res.requires_onsite_intervention?.length) toast('A vehicle is unloading at that bay. Someone on site must handle it.', true)
  }
  const closedBays = ops.bays.filter((b) => b.closed)
  return h('div', { class: 'stack' },
    page('Disruptions', 'Record what changed on the ground. Only slots that can no longer happen, or slip too far, are marked out of date and replanned.'),
    !['ALLOCATION_FINALIZED', 'SETUP_ACTIVE', 'OPEN'].includes(ctx.event.stage) && h('div', { class: 'note blue' }, 'Disruptions apply once stalls are allocated.'),
    h('div', { class: 'seg' }, Object.entries(TYPES).map(([k, label]) => h('button', { type: 'button', 'aria-pressed': String(k === type), onclick: () => ctx.go(ctx.link(`disruptions/${k}`)) }, label))),
    h('div', { class: 'two' }, h('div', { class: 'card' }, form(spec, 'Record', record)),
      h('div', { class: 'stack' }, closedBays.length ? closedBays.map((b) => h('div', { class: 'note' }, `Bay ${b.code} is closed${b.closed_until_at ? ` until ${time(b.closed_until_at)}` : ''}.`)) : h('div', { class: 'flat' }, 'All bays are open.'), h('a', { class: 'btn', href: ctx.link('schedule') }, 'See the plan'))),
    h('h2', null, 'History'),
    table(['When', 'What', 'Affected'], log.items.map((d) => [when(d.created_at), words(d.type), d.affected_vendor_ids.map((i) => w.vendorName[i]).join(', ') || 'Nobody']), 'No disruptions recorded'))
}

// ── Assistance ──
export async function assistance(ctx) {
  const [res, people] = await Promise.all([api('GET', `${ctx.base}/assistance`), all(`${ctx.base}/vendors`)])
  const count = (s) => res.items.filter((r) => r.state === s).length
  const post = (r, path, body, done) => run(() => api('POST', `${ctx.base}/assistance/${r.id}/${path}`, body, { idem: true }), done)
  const text = (title, label, key, r, path) => () => ask(title, [[key, label, 'textarea', { required: true, full: true }]], title, (v) => post(r, path, key === 'reason' ? { ...v, confirmed_released: true } : v, 'Saved'))
  async function assign(r) {
    const eligible = (await api('GET', `${ctx.base}/assistance/${r.id}/eligible-volunteers`)).items
    const boxes = eligible.map(() => h('input', { type: 'checkbox' }))
    const close = modal(`Send help to ${r.vendor_name}`, h('p', null, `${r.helpers_requested} helper(s) asked for.`),
      eligible.length ? h('div', { class: 'stack' }, eligible.map((v, i) => h('label', { class: 'check' }, boxes[i], `${v.name} (${words(v.zone_role)} for this zone)`))) : empty('Nobody is free on shift right now'),
      btn('Assign', async () => { if (await post(r, 'assign', { volunteer_ids: eligible.filter((_, i) => boxes[i].checked).map((v) => v.volunteer_id) }, 'Volunteer assigned')) close() }, 'solid'))
  }
  async function notes(r) {
    const full = await api('GET', `${ctx.base}/assistance/${r.id}`)
    ask(`Notes: ${r.vendor_name}`, [['note', 'Add a note', 'textarea', { required: true, full: true }]], 'Add note', (v) => post(r, 'notes', v, 'Note added'), (full.notes || []).map((n) => `${time(n.created_at)} ${n.note}`).join(' · ') || 'No notes yet. Vendors never see these.')
  }
  const priority = (r) => ask('Change request', [['priority', 'Priority', 'select', { value: r.priority, choices: ['LOW', 'NORMAL', 'HIGH'] }], ['helpers_requested', 'Helpers', 'number', { value: r.helpers_requested, min: 1 }], ['reason', 'Reason', 'text', { required: true, full: true }]], 'Save', (v) => run(() => api('PATCH', `${ctx.base}/assistance/${r.id}`, v.helpers_requested === r.helpers_requested ? { priority: v.priority, reason: v.reason } : v), 'Request updated'))
  const raise = () => ask('Request help for a vendor', [['vendor_id', 'Vendor', 'select', { choices: people.filter((v) => !['CANCELLED', 'NO_SHOW', 'DECLINED'].includes(v.status)).map((v) => [v.id, v.name]), required: true }], ['category', 'Kind of help', 'select', { value: 'GENERAL', choices: ['ELECTRICITY', 'WATER', 'EQUIPMENT', 'SUPPLIES', 'EXTRA_HELP', 'GENERAL'] }], ['priority', 'Priority', 'select', { value: 'NORMAL', choices: ['LOW', 'NORMAL', 'HIGH'] }], ['helpers_requested', 'Helpers', 'number', { value: 1, min: 1, required: true }], ['description', 'What is wrong', 'textarea', { required: true, full: true }]], 'Send', (v) => run(() => api('POST', `${ctx.base}/assistance`, v, { idem: true }), 'Request logged'))
  return h('div', { class: 'stack' },
    page('Assistance', 'Help requests while the event is open. Volunteers are sent only when you assign them.', ctx.event.stage === 'OPEN' && btn('Request help for a vendor', raise, 'solid')),
    ctx.event.stage !== 'OPEN' && h('div', { class: 'note blue' }, 'Help requests open with the event. Before that, vendors report setup issues, which appear on Live setup.'),
    h('div', { class: 'grid' }, stat(count('OPEN'), 'open'), stat(count('ASSIGNED'), 'assigned'), stat(count('IN_PROGRESS'), 'in progress'), stat(count('RESOLVED'), 'resolved')),
    res.items.length ? res.items.map((r) => h('div', { class: 'card stack' },
      h('div', { class: 'row between' }, h('h3', null, `${r.vendor_name}: ${words(r.category)}`), h('div', { class: 'row' }, chip(r.priority), chip(r.state))),
      h('p', null, r.description),
      h('p', { class: 'small muted' }, `${when(r.created_at)} · ${r.assignments.map((a) => `${a.name} (${words(a.state).toLowerCase()})`).join(', ') || r.queue_reason && words(r.queue_reason) || (['RESOLVED', 'CANCELLED'].includes(r.state) ? words(r.state) : 'Nobody assigned')}${r.resolution_note ? ` · ${r.resolution_note}` : ''}`),
      h('div', { class: 'row' },
        r.state === 'OPEN' && [btn('Choose volunteers', () => assign(r), 'solid sm'), btn('Auto-assign', () => post(r, 'auto-assign', {}, 'Checked for free helpers'), 'sm')],
        r.state === 'ASSIGNED' && btn('Mark started', () => post(r, 'start', {}, 'In progress'), 'sm solid'),
        ['ASSIGNED', 'IN_PROGRESS'].includes(r.state) && [btn('Resolve', text('Resolve', 'What was done', 'resolution_note', r, 'resolve'), 'sm'), btn('Put back in queue', text('Requeue', 'Reason (helpers are released)', 'reason', r, 'requeue'), 'sm')],
        !['RESOLVED', 'CANCELLED'].includes(r.state) && [btn('Change', () => priority(r), 'sm'), btn('Cancel', text('Cancel request', 'Reason', 'reason', r, 'cancel'), 'sm danger')],
        btn('Notes', () => notes(r), 'sm')))) : empty('No help requests'))
}

// ── Analytics ──
const STATUS_COLOUR = { READY: '#1d936a', SETTING_UP: '#f4a91f', UNLOADING: '#3a6fd6', CALLED: '#8fb0ee', WAITING: '#ee6c4d', SCHEDULED: '#c2c8da', ALLOCATED: '#dce0eb', NO_SHOW: '#cf3f5a', CANCELLED: '#8b92ab' }
export async function analytics(ctx) {
  const a = await api('GET', `${ctx.base}/analytics`)
  const mins = (m) => (m?.mean == null ? '—' : `${Math.round(m.mean)} min`)
  const pct = (v) => (v == null ? 'No data' : `${v}%`)
  return h('div', { class: 'stack' },
    page('Analytics', 'Actual figures come from times recorded on the ground; forecasts come from the published plan. They are kept apart.'),
    h('h2', null, 'Actual so far'),
    h('div', { class: 'grid' }, stat(`${a.actual.ready_count}/${a.actual.vendors_total}`, 'stalls ready'), stat(a.actual.ready_before_opening_count, 'ready before opening'), stat(mins(a.actual.wait_min), `average wait (n=${a.actual.wait_min.sample_size})`), stat(mins(a.actual.setup_min), `average setup (n=${a.actual.setup_min.sample_size})`), ),
    h('div', { class: 'grid' }, stat(a.actual.waiting_not_started_count, 'waiting to start'), stat(a.actual.wait_min.max == null ? '—' : `${Math.round(a.actual.wait_min.max)} min`, 'longest wait')),
    h('div', { class: 'two', style: 'grid-template-columns:minmax(0,1.2fr) minmax(0,1fr)' },
      h('div', { class: 'stack' }, h('h2', null, 'Vendors by status'),
        Object.keys(a.actual.vendors_by_status).length ? donut(Object.entries(a.actual.vendors_by_status), STATUS_COLOUR) : empty('No vendors yet')),
      h('div', { class: 'stack' }, h('h2', null, 'Use of bays and volunteers'),
        h('div', { class: 'grid', style: 'grid-template-columns:1fr 1fr' }, gauge(a.actual.bay_utilisation_pct, 'Bay use'), gauge(a.actual.volunteer_utilisation_pct, 'Volunteer time unloading')))),
    h('h2', null, 'Forecast from the published plan'),
    h('div', { class: 'grid' }, stat(`${a.projected.on_time_count}/${a.projected.denominator}`, 'forecast ready by opening'), stat(a.projected.late_count, 'forecast late'), stat(a.projected.unscheduled_count, 'without a slot'), stat(a.unresolved.disruption_count, 'disruptions'), stat(a.schedule.replans, 'replans')),
    h('h2', null, 'Assistance and premium'),
    h('div', { class: 'grid' }, stat(a.assistance.request_count, 'requests'), stat(a.assistance.resolved_count, 'resolved'), stat(a.assistance.request_count ? `${Math.round(100 * a.assistance.resolved_count / a.assistance.request_count)}%` : '—', 'resolution rate'), stat(mins(a.assistance.resolution_min), 'average time to resolve'), stat(a.premium ? rupees(a.premium.confirmed_paise) : 'No auction', 'premium confirmed (simulated)')))
}

export async function notifications(ctx) {
  const list = (await api('GET', `${ctx.base}/notifications`)).items
  const open = { SETUP_ISSUE_REPORTED: 'live', HELPER_UNABLE: 'assistance', HELPER_FREED: 'assistance', ASSISTANCE_UPDATED: 'assistance', PLAN_STALE: 'schedule', SCHEDULE_UPDATED: 'schedule', AUCTION_RESULT: 'auction' }
  return h('div', { class: 'stack' }, page('Notifications', `For ${ctx.event.name} only.`),
    list.length ? list.map((n) => h('div', { class: n.read_at ? 'flat row between' : 'note row between' },
      h('div', null, h('div', { class: 'small muted' }, `${words(n.kind)} · ${when(n.created_at)}`), n.payload?.message || words(n.kind)),
      h('div', { class: 'row' }, h('a', { class: 'btn sm', href: ctx.link(open[n.kind] || 'overview') }, 'Open'), !n.read_at && btn('Mark read', (b) => run(() => api('POST', `${ctx.base}/notifications/${n.id}/read`), null, b), 'sm')))) : empty('Nothing yet'))
}
