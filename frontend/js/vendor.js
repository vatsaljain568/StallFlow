// Vendor screens (phone first).
import { api } from './api.js'
import { h, btn, chip, empty, form, ask, run, words, when, time, rupees, toInput, tiles, journey, icon } from './ui.js'
import { until } from './org-setup.js'
import { scene3d } from './venue3d.js'
import { vendorFields, vendorBody } from './org-setup.js'
import { updatesView, accountView } from './shared.js'

const mine = (ctx) => `${ctx.base}/vendors/${ctx.id}`
const get = (ctx) => api('GET', mine(ctx))
const allocationOf = async (ctx) => (await api('GET', `${mine(ctx)}/allocation`)).allocation
const scheduleOf = (ctx) => api('GET', `${mine(ctx)}/schedule`)
const post = (ctx, path, body, done, button) => run(() => api('POST', `${mine(ctx)}/${path}`, body, { idem: true }), done, button)
const before = (ctx) => ['DRAFT', 'ONBOARDING'].includes(ctx.event.stage)
const NEEDED = ['required_width_m', 'required_length_m', 'requires_electricity', 'requires_water', 'vehicle_type', 'eta_at']
const complete = (v) => NEEDED.every((k) => v[k] != null)
// "Confirmed" only means they said yes; say where the stall stands.
const standing = (ctx, v) => (v.status !== 'CONFIRMED' ? words(v.status) : !before(ctx) ? 'No stall' : complete(v) ? 'Waiting for a stall' : 'Confirmed')
const link = (to, label, cls = 'btn') => h('a', { class: cls, href: `#/v/${to}` }, label)
const JOURNEY = ['Accept', 'Needs', 'Stall', 'Time', 'Arrive', 'Ready']
function stepOf(v) {
  if (['INVITED', 'DECLINED'].includes(v.status)) return 0
  if (v.status === 'CONFIRMED') return complete(v) ? 2 : 1
  if (v.status === 'ALLOCATED') return 3
  if (v.status === 'SCHEDULED') return 4
  if (['WAITING', 'CALLED', 'UNLOADING', 'SETTING_UP'].includes(v.status)) return 5
  return v.status === 'READY' ? 6 : -1
}
// The one thing a vendor needs on the day: when and where.
const arriveCard = (a) => h('div', { class: 'arrive' },
  h('div', null, h('small', null, 'Arrive by'), h('strong', { class: 'rz' }, time(a.recommended_arrival_at)), h('span', { class: 'soon' }, icon('clock'), until(a.recommended_arrival_at))),
  h('dl', null, h('div', null, h('dt', null, 'Bay'), h('dd', null, a.bay_code)), h('div', null, h('dt', null, 'Unload'), h('dd', null, `${time(a.unload_start_at)}`)), h('div', null, h('dt', null, 'Helpers'), h('dd', null, a.helper_count))))

export async function home(ctx) {
  const [v, allocation, plan] = await Promise.all([get(ctx), allocationOf(ctx), scheduleOf(ctx)])
  const a = plan.assignment
  let action
  if (['INVITED', 'DECLINED'].includes(v.status) && before(ctx)) {
    action = h('div', { class: 'card stack' }, h('h2', null, `${v.name}, you’re invited`), h('p', null, 'Accept to tell the organiser what you need and get your stall and unloading time.'),
      h('div', { class: 'row' }, btn('Accept', (b) => post(ctx, 'respond', { accepted: true }, 'Accepted', b), 'solid'), v.status === 'INVITED' && btn('Decline', (b) => post(ctx, 'respond', { accepted: false }, 'Declined', b))))
  } else if (v.status === 'INVITED') {
    action = h('div', { class: 'card stack' }, h('p', null, 'Accepting has closed because stalls are already allocated.'), btn('Decline', (b) => post(ctx, 'respond', { accepted: false }, 'Declined', b)))
  } else {
    const [title, text, to, label] = {
      DECLINED: ['You declined', 'Ask the organiser if this has changed.'],
      CANCELLED: ['You cancelled', v.exclusion_reason || 'Your participation has ended.'],
      NO_SHOW: ['Marked as not arrived', 'Talk to the organiser at the gate.'],
      CONFIRMED: !before(ctx) ? ['No stall for you', v.exclusion_reason || 'No stall could be matched to your needs. Ask the organiser.', 'needs', 'My needs']
        : complete(v) ? ['Waiting for a stall', 'Your needs are saved. Your stall appears here once the organiser allocates stalls.', 'needs', 'Change my needs']
          : ['Complete your needs', 'Stalls are matched from what you tell us.', 'needs', 'My needs'],
      ALLOCATED: [`Stall ${allocation?.stall_code || ''} is yours`, 'Your unloading time appears when the organiser publishes the plan.', 'stall', 'See my stall'],
      SCHEDULED: a?.unload_start_at ? [`Arrive by ${time(a.recommended_arrival_at)}`, `Unload at bay ${a.bay_code} from ${time(a.unload_start_at)}. Check in when you reach the venue.`, 'arrival', 'I’m at the venue'] : ['Waiting for a time', a?.explanation || 'The organiser is replanning.', 'schedule', 'My schedule'],
      WAITING: ['You’re checked in', 'Stay near the waiting area until you are called.', 'arrival', 'My progress'],
      CALLED: [`Drive to bay ${a?.bay_code || ''}`, 'You have been called.', 'arrival', 'My progress'],
      UNLOADING: ['Unloading', 'Staff confirm when you finish.', 'arrival', 'My progress'],
      SETTING_UP: ['Set up your stall', 'Tell us when you are ready for customers.', 'arrival', 'I’m ready'],
      READY: ['You’re ready for customers', ctx.event.stage === 'OPEN' ? 'Ask for help any time.' : 'Gates open ' + time(ctx.event.opening_at), ctx.event.stage === 'OPEN' ? 'help' : 'stall', ctx.event.stage === 'OPEN' ? 'Request help' : 'My stall'],
    }[v.status] || [words(v.status), '']
    const card = v.status === 'SCHEDULED' && a?.unload_start_at && a.validity !== 'STALE'
    action = card ? h('div', { class: 'act stack' }, h('h2', null, 'Your unloading slot'), arriveCard(a), h('p', { class: 'small muted' }, 'Check in at the gate when you reach the venue.'), link(to, label, 'btn solid wide'))
      : h('div', { class: 'act stack' }, h('h2', null, title), h('p', null, text), to && link(to, label, 'btn solid wide'))
  }
  const at = stepOf(v)
  return [h('div', { class: 'hero stack', style: 'gap:6px' }, h('div', { class: 'small', style: 'opacity:.75' }, ctx.event.location), h('h2', null, ctx.event.name), h('div', null, `Opens ${when(ctx.event.opening_at)}`), h('div', null, h('span', { class: 'chip' }, standing(ctx, v)))),
    at >= 0 && h('div', { class: 'card' }, journey(JOURNEY, at)),
    action,
    tiles([['#/v/needs', 'My needs', 'vendors', before(ctx) ? 'Size, power, vehicle' : 'Contact details'], ['#/v/stall', 'My stall', 'stall', allocation?.stall_code || 'Not yet'],
      ['#/v/schedule', 'Schedule', 'schedule', a?.unload_start_at ? time(a.recommended_arrival_at) : 'Not yet'], ctx.event.stage === 'ONBOARDING' ? ['#/v/bids', 'Premium bids', 'auction', 'Simulated'] : ['#/v/requests', 'Help requests', 'assistance', ctx.event.stage === 'OPEN' ? 'Ask for a hand' : 'Opens with event'],
      ['#/v/account', 'Account', 'account', 'Sign out']])]
}

export async function needs(ctx) {
  const v = await get(ctx)
  const full = before(ctx)
  const keep = full ? null : ['contact_name', 'contact_phone', 'notes']
  const canCancel = ['CONFIRMED', 'ALLOCATED', 'SCHEDULED', 'WAITING'].includes(v.status)
  return [h('h1', null, 'My needs'),
    h('p', { class: 'muted' }, full ? 'Fill in every field so you can be matched to a stall. You can change these until stalls are allocated.' : 'Stalls are allocated, so only contact details and notes can change.'),
    ctx.event.stage === 'CLOSED' ? empty('The event is closed') : form(vendorFields(v).filter(([k]) => !keep || keep.includes(k)), 'Save', async (values) => {
      await run(() => api('PATCH', mine(ctx), vendorBody(values, keep)), 'Saved')
    }),
    canCancel && btn('Cancel my participation', () => ask('Cancel participation', [['reason', 'Reason', 'text', { required: true, full: true }]], 'Cancel my participation', (x) => post(ctx, 'cancel', x, 'Participation cancelled'), 'This releases your stall and cannot be undone.'), 'danger wide')]
}

export async function venue(ctx) {
  const [v, v3, auction] = await Promise.all([get(ctx), api('GET', `${ctx.base}/venue`).catch(() => null), api('GET', `${ctx.base}/auction`)])
  if (!v3) return [h('h1', null, 'The venue'), empty('The venue is not published yet')]
  const zones = (await api('GET', `${ctx.base}/zones`)).items
  const fits = (e) => (e.vendor_view?.availability === 'AVAILABLE' && e.vendor_view.compatible !== false ? (e.vendor_view.compatible ? '#3f8f6b' : null) : '#9b978c')
  const prefer = (value) => (b) => post(ctx, 'allocation-preference', { preference: value }, 'Preference saved', b)
  return [h('h1', null, 'The venue'), h('p', { class: 'muted' }, 'Fly in to any zone. Green stalls fit your needs; grey ones are taken or don’t fit.'),
    scene3d(v3, { zones, colour: (e) => (e.kind === 'STALL' ? fits(e) : null) }),
    h('div', { class: 'card stack' }, h('h2', null, 'Stall preference'),
      h('p', null, `Standard allocation matches you to a compatible stall for ${rupees(ctx.event.base_fee_paise)} (simulated). It doesn’t guarantee a location.`),
      chip('CONFIRMED', `${words(v.allocation_preference)} allocation`),
      ctx.event.stage === 'ONBOARDING' && (v.allocation_preference === 'PREMIUM'
        ? h('div', { class: 'row' }, btn('Switch to standard', prefer('STANDARD')), link('bids', 'Go to bidding', 'btn solid'))
        : auction.status !== 'DISABLED' && btn('I want to bid for a premium stall', prefer('PREMIUM'))))]
}

export async function stall(ctx) {
  const [allocation, v3] = await Promise.all([allocationOf(ctx), api('GET', `${ctx.base}/venue`).catch(() => null)])
  if (!allocation || !v3) return [h('h1', null, 'My stall'), empty('No stall yet', 'Your stall appears here after allocation.')]
  const e = v3.elements.find((x) => x.id === allocation.stall_id)
  const zones = (await api('GET', `${ctx.base}/zones`)).items
  const answer = (accepted) => (b) => run(() => api('POST', `${ctx.base}/allocations/${allocation.id}/confirm`, { accepted }), accepted ? 'Stall confirmed' : 'Stall released', b)
  return [h('div', { class: 'hero stack', style: 'gap:8px' }, h('div', null, zones.find((z) => z.id === e?.zone_id)?.name || 'Your stall'), h('h1', null, allocation.stall_code),
    h('dl', { class: 'kv' }, h('dt', null, 'Size'), h('dd', null, `${e.width_m} × ${e.height_m} m`),
      h('dt', null, 'Facilities'), h('dd', null, [e.properties.electricity && 'Electricity', e.properties.water && 'Water'].filter(Boolean).join(', ') || 'None'),
      h('dt', null, 'Allocation'), h('dd', null, `${words(allocation.source)}, ${words(allocation.status).toLowerCase()}`),
      h('dt', null, 'Fee (simulated)'), h('dd', null, rupees(allocation.total_paise)))),
  allocation.status === 'RESERVED' && h('div', { class: 'card stack' }, h('p', null, `You won this premium stall for an extra ${rupees(allocation.premium_paise)} (simulated). Confirm before the deadline.`), h('div', { class: 'row' }, btn('Confirm stall', answer(true), 'go'), btn('Release it', answer(false)))),
  scene3d(v3, { zones, focus: allocation.stall_id }),
  link('schedule', 'My schedule', 'btn wide')]
}

export async function schedule(ctx) {
  const [plan, v] = await Promise.all([scheduleOf(ctx), get(ctx)])
  const a = plan.assignment
  const later = ['ALLOCATED', 'SCHEDULED'].includes(v.status) && btn('I’ll arrive at a different time', () => ask('New arrival time', [['eta_at', 'I will arrive at', 'datetime-local', { value: toInput(v.eta_at), required: true, full: true }], ['reason', 'Reason', 'text', { full: true }]], 'Tell the organiser', (x) => run(() => api('POST', `${mine(ctx)}/eta`, x), 'Organiser updated')), 'wide')
  if (!a) return [h('h1', null, 'My schedule'), empty('No unloading time yet', 'It appears when the organiser publishes the plan.'), later]
  return [h('h1', null, 'My schedule'), h('p', { class: 'muted' }, `Plan version ${plan.number}, published ${when(plan.published_at)}`),
    a.validity === 'STALE' && h('div', { class: 'note' }, h('b', null, 'This time is out of date. '), a.explanation || 'Wait for the new plan.'),
    a.unload_start_at ? h('div', { class: 'hero stack' }, h('div', null, 'Arrive by'), h('div', { class: 'rz', style: 'font-size:56px;line-height:1' }, time(a.recommended_arrival_at)), a.validity !== 'STALE' && h('div', null, h('span', { class: 'chip' }, until(a.recommended_arrival_at))),
      h('dl', { class: 'kv' }, h('dt', null, 'Loading bay'), h('dd', null, a.bay_code), h('dt', null, 'Unloading'), h('dd', null, `${time(a.unload_start_at)} to ${time(a.unload_end_at)}`), h('dt', null, 'Helpers'), h('dd', null, a.helper_count), h('dt', null, 'Stall ready by'), h('dd', null, time(a.estimated_ready_at))),
      h('div', null, h('span', { class: 'chip' }, words(a.classification)))) : empty('No time in this plan', a.explanation),
    a.unload_start_at && a.validity !== 'STALE' && (a.acknowledged_at ? h('p', { class: 'muted' }, `You confirmed you saw this at ${time(a.acknowledged_at)}.`) : btn('I’ve seen this plan', (b) => run(() => api('POST', `${mine(ctx)}/schedule/ack`, { schedule_id: plan.schedule_id }), 'Thanks', b), 'go wide')),
    later, link('stall', 'See my stall on the venue', 'btn wide')]
}

export async function arrival(ctx) {
  const [v, plan] = await Promise.all([get(ctx), scheduleOf(ctx)])
  const a = plan.assignment
  const order = ['SCHEDULED', 'WAITING', 'CALLED', 'UNLOADING', 'SETTING_UP', 'READY']
  const at = order.indexOf(v.status === 'ALLOCATED' ? 'SCHEDULED' : v.status)
  const steps = [['Check in at the venue', a?.recommended_arrival_at ? `Please arrive by ${time(a.recommended_arrival_at)}` : ''], ['Wait to be called', 'Stay near the waiting area'], ['Drive to your bay', a?.bay_code ? `Bay ${a.bay_code}` : ''], ['Unload', 'Staff confirm the start and finish'], ['Set up your stall', a?.estimated_ready_at ? `Expected ready ${time(a.estimated_ready_at)}` : ''], ['Ready for customers', '']]
  const setupDay = ['ALLOCATION_FINALIZED', 'SETUP_ACTIVE'].includes(ctx.event.stage)
  const holder = h('div')
  const showCode = async (b) => {
    b.disabled = true
    try {
      const made = await api('POST', `${mine(ctx)}/check-in-code`, {})
      ctx.hold = () => true
      // The QR image comes from our own API; an <img> cannot run anything inside it.
      holder.replaceChildren(h('div', { class: 'card stack', style: 'align-items:center' }, h('h3', null, 'Show this at the gate'),
        h('img', { alt: 'Check-in QR code', style: 'width:220px;height:220px;background:#fff', src: `data:image/svg+xml;charset=utf-8,${encodeURIComponent(made.qr_svg)}` }),
        h('code', { style: 'word-break:break-all;font-size:12px' }, made.code), h('p', { class: 'small muted' }, `Works once, until ${time(made.expires_at)}.`)))
    } catch (error) { run(() => Promise.reject(error)) } finally { b.disabled = false }
  }
  return [h('h1', null, 'Arrival and setup'),
    h('div', { class: 'card' }, h('ol', { class: 'steps' }, steps.map(([title, sub], i) => h('li', { class: i < at || v.status === 'READY' ? 'done' : i === at ? 'now' : '' }, h('b', null, title), h('div', { class: 'small muted' }, sub))))),
    ['ALLOCATED', 'SCHEDULED'].includes(v.status) && setupDay && [btn('I’ve arrived, check me in', (b) => post(ctx, 'check-in', {}, 'Checked in', b), 'go wide'), btn('Show my check-in QR', showCode, 'wide'), holder],
    ['ALLOCATED', 'SCHEDULED'].includes(v.status) && !setupDay && h('p', { class: 'muted' }, 'Check-in opens on setup day.'),
    v.status === 'SETTING_UP' && btn('My stall is ready', (b) => post(ctx, 'ready', {}, 'Great, you’re ready', b), 'go wide'),
    ctx.event.stage === 'SETUP_ACTIVE' && btn('Report a setup problem', () => ask('Report a setup problem', [['description', 'What is wrong', 'textarea', { required: true, full: true }]], 'Send to organiser', (x) => run(() => api('POST', `${mine(ctx)}/report-issue`, x), 'Sent to the organiser')), 'wide')]
}

export async function bids(ctx) {
  const [auction, v, v3] = await Promise.all([api('GET', `${ctx.base}/auction`), get(ctx), api('GET', `${ctx.base}/venue`).catch(() => null)])
  const head = [h('h1', null, 'Premium bidding'), h('p', { class: 'muted' }, 'Amounts are simulated; nothing is charged.')]
  if (auction.status === 'DISABLED') return [...head, empty('No premium auction', 'Every vendor gets standard allocation for this event.')]
  const eligible = v.status === 'CONFIRMED' && v.allocation_preference === 'PREMIUM'
  const open = auction.status === 'OPEN'
  const bid = (s) => ask(`Bid for ${s.code}`, [['amount', 'Your bid (₹)', 'number', { value: s.minimum_next_bid_paise / 100, min: s.minimum_next_bid_paise / 100, required: true, full: true }]], 'Place bid', (x) => run(() => api('POST', `${ctx.base}/auction/bids`, { stall_id: s.stall_id, amount_paise: Math.round(x.amount * 100) }, { idem: true }), 'Bid placed'), `At least ${rupees(s.minimum_next_bid_paise)}, on top of the standard fee.`)
  const won = auction.my_reservation
  return [...head, h('div', { class: 'row' }, chip(auction.status), h('span', null, open ? `Closes ${when(auction.close_at)}` : `Opens ${when(auction.open_at)}`)),
    won && h('div', { class: 'act stack' }, h('h2', null, `Stall ${v3?.elements.find((e) => e.id === won.stall_id)?.code || ''}: ${words(won.status)}`), h('p', null, `Premium ${rupees(won.premium_paise)}. Confirm by ${when(won.confirm_by)}.`), link('stall', 'Open my stall', 'btn solid')),
    !eligible && !won && h('div', { class: 'note' }, 'To bid, accept the invitation, complete your needs and choose premium on the Venue tab.'),
    auction.stalls.map((s) => h('div', { class: 'card stack', style: 'gap:8px' }, h('div', { class: 'row between' }, h('h2', null, s.code), s.my_status && chip(s.my_status)),
      h('dl', { class: 'kv' }, h('dt', null, 'Highest bid'), h('dd', null, s.highest_bid_paise ? rupees(s.highest_bid_paise) : 'No bids'), h('dt', null, 'Next bid at least'), h('dd', null, rupees(s.minimum_next_bid_paise))),
      open && eligible && btn('Place a bid', () => bid(s), 'solid')))]
}

export async function help(ctx) {
  if (ctx.event.stage !== 'OPEN') return [h('h1', null, 'Request help'), empty('Help requests open with the event', 'During setup, report a setup problem from the Arrival tab.'), link('arrival', 'Go to Arrival', 'btn wide')]
  const helpers = await api('GET', `${mine(ctx)}/assigned-volunteer`)
  const who = [helpers.primary, ...helpers.general].filter(Boolean)
  return [h('h1', null, 'Request help'),
    who.length > 0 && h('div', { class: 'flat' }, h('b', null, `${helpers.zone.name} volunteers`), who.map((x) => h('div', null, x.name, x.contact_phone ? [' · ', h('a', { href: `tel:${x.contact_phone.replaceAll(' ', '')}` }, x.contact_phone)] : '', x.available ? '' : ' (away)'))),
    form([['category', 'Kind of help', 'select', { value: 'GENERAL', choices: ['ELECTRICITY', 'WATER', 'EQUIPMENT', 'SUPPLIES', 'EXTRA_HELP', 'GENERAL'], full: true }], ['priority', 'Priority', 'select', { value: 'NORMAL', choices: ['LOW', 'NORMAL', 'HIGH'] }], ['helpers_requested', 'Helpers', 'number', { value: 1, min: 1, required: true }], ['description', 'What is wrong', 'textarea', { required: true, full: true }]], 'Send request', async (v) => {
      await api('POST', `${ctx.base}/assistance`, v, { idem: true })
      ctx.go('#/v/requests')
    }),
    h('p', { class: 'small muted' }, 'For a medical or safety emergency, speak to staff on site. This is not an emergency service.')]
}

export async function requests(ctx) {
  const items = (await api('GET', `${ctx.base}/assistance`)).items
  const send = (title, path, key, r, done) => () => ask(title, [[key, 'Message', 'textarea', { required: true, full: true }]], title, (v) => run(() => api('POST', `${ctx.base}/assistance/${r.id}/${path}`, v, { idem: true }), done))
  return [h('h1', null, 'My requests'), ctx.event.stage === 'OPEN' && link('help', 'New request', 'btn go wide'),
    items.length ? items.map((r) => h('div', { class: 'card stack', style: 'gap:8px' }, h('div', { class: 'row between' }, h('h3', null, words(r.category)), chip(r.state)),
      h('p', null, r.description), h('p', { class: 'small muted' }, r.assignments.length ? `Helping: ${r.assignments.map((a) => a.name).join(', ')}` : r.state === 'RESOLVED' ? 'Done' : r.state === 'CANCELLED' ? 'Cancelled' : r.queue_reason ? words(r.queue_reason) : 'Waiting for the organiser'),
      r.resolution_note && h('p', null, `Resolved: ${r.resolution_note}`),
      h('div', { class: 'row' }, ['OPEN', 'ASSIGNED'].includes(r.state) && btn('Cancel', send('Cancel request', 'cancel', 'reason', r, 'Request cancelled'), 'sm danger'), r.state !== 'CANCELLED' && btn('Send feedback', send('Send feedback', 'feedback', 'description', r, 'Feedback sent'), 'sm')))) : empty('No requests', ctx.event.stage === 'OPEN' ? null : 'Help requests open with the event.')]
}

export const updates = (ctx) => updatesView(ctx, (n) => `#/v/${{ CALLED: 'arrival', SCHEDULE_UPDATED: 'schedule', PLAN_STALE: 'schedule', AUCTION_OUTBID: 'bids', AUCTION_RESULT: 'bids', ASSISTANCE_UPDATED: 'requests' }[n.kind] || 'home'}`)
export const account = (ctx) => accountView(ctx, 'Vendor')
