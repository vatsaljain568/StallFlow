import { lights } from './motion.js'
// Small DOM helpers. Text is always set as text, never as HTML.
export function h(tag, attrs, ...children) {
  const svg = tag.startsWith('svg:')
  const el = svg ? document.createElementNS('http://www.w3.org/2000/svg', tag.slice(4)) : document.createElement(tag)
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value == null || value === false) continue
    if (key.startsWith('on')) el.addEventListener(key.slice(2), value)
    else if (key === 'value') el.dataset.value = value, el.value = value
    else el.setAttribute(key, value === true ? '' : value)
  }
  for (const child of children.flat(Infinity)) {
    if (child == null || child === false) continue
    el.append(child instanceof Node ? child : document.createTextNode(String(child)))
  }
  // A <select> can only take its value once its options exist.
  // A value matching no option would leave the list blank; keep the first option instead.
  if (tag === 'select' && attrs?.value != null && [...el.options].some((o) => o.value === String(attrs.value))) el.value = attrs.value
  return el
}

export const words = (s) => (s ? String(s).toLowerCase().replaceAll('_', ' ').replace(/^./, (c) => c.toUpperCase()) : '—')
export const rupees = (paise) => (paise == null ? '—' : `₹${(paise / 100).toLocaleString('en-IN')}`)

let zone = 'Asia/Kolkata'
export const setZone = (z) => { zone = z || zone }
const fmt = (opts, iso) => (iso ? new Intl.DateTimeFormat('en-IN', { timeZone: zone, ...opts }).format(new Date(iso)) : '—')
export const time = (iso) => fmt({ hour: '2-digit', minute: '2-digit', hour12: true }, iso)
export const when = (iso) => fmt({ day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true }, iso)
export const day = (iso) => fmt({ day: 'numeric' }, iso)
export const month = (iso) => fmt({ month: 'short' }, iso)

// <input type=datetime-local> works in the browser's zone; the API takes ISO with offset.
export const toInput = (iso) => {
  if (!iso) return ''
  const d = new Date(iso)
  return new Date(d - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
export const fromInput = (v) => (v ? new Date(v).toISOString() : null)

const TONE = {
  READY: 'ok', ON_TIME: 'ok', CONFIRMED: 'ok', PUBLISHED: 'ok', DONE: 'ok', RESOLVED: 'ok', VALID: 'ok', AVAILABLE: 'ok', LEADING: 'ok',
  UNLOADING: 'warn', SETTING_UP: 'warn', CALLED: 'warn', LATE: 'warn', SETUP_ACTIVE: 'warn', IN_PROGRESS: 'warn', ACTIVE: 'warn', OUTBID: 'warn', QUEUED: 'warn', RUNNING: 'warn', RESERVED: 'warn',
  CANCELLED: 'bad', NO_SHOW: 'bad', STALE: 'bad', UNSCHEDULED: 'bad', FAILED: 'bad', DECLINED: 'bad', HIGH: 'bad',
  SCHEDULED: 'info', ALLOCATED: 'info', OPEN: 'info', ONBOARDING: 'info', PROPOSED: 'info', ASSIGNED: 'info', WAITING: 'info', INVITED: 'off', DRAFT: 'off', CLOSED: 'off', SUPERSEDED: 'off', RELEASED: 'off',
}
export const chip = (value, label) => h('span', { class: `chip ${TONE[value] || 'off'}` }, label || words(value))

export const stat = (value, label) => h('div', { class: 'stat' }, h('b', null, value ?? '—'), h('span', null, label))

export const page = (title, sub, ...actions) => h('div', { class: 'row between rule page-head' },
  lights(),
  h('div', null, h('h1', null, title), sub && h('p', { class: 'muted' }, sub)),
  h('div', { class: 'row' }, actions))

export const table = (heads, rows, emptyText) => (rows.length
  ? h('div', { class: 'table' }, h('table', null,
    h('thead', null, h('tr', null, heads.map((x) => h('th', null, x)))),
    h('tbody', null, rows.map((r) => h('tr', null, r.map((c) => h('td', null, c)))))))
  : empty(emptyText || 'Nothing here yet'))
// Pixel sprites for empty states, drawn in the app's own colours.
const SPRITE_INK = { n: '#18234d', g: '#f4a91f', c: '#ee6c4d', w: '#ffffff', s: '#8fb0ee', d: '#0f1736', y: '#ffd27a' }
const SPRITES = {
  stall: ['..gggggggg..', '.gcgcgcgcgg.', 'gcgcgcgcgcgc', 'nnnnnnnnnnnn', '.w........w.', '.w.yy..cc.w.', '.wnnnnnnnnw.', '.wnwwnnwwnw.', '.wnnnnnnnnw.'],
  van: ['nnnnnnnnnnnnn.....', 'nwwwwwwwwwwwn.....', 'nwggggggggwwnnnn..', 'nwwwwwwwwwwwnssnn.', 'nwwwwwwwwwwwnnnnnn', 'nnnnnnnnnnnnnnnnnn', '..dd.........dd...', '.dwwd.......dwwd..', '..dd.........dd...'],
  lantern: ['...nn...', '..nnnn..', '.cgyygc.', 'cgyyyygc', 'cgyyyygc', 'cgyyyygc', '.cgggc..', '..nnnn..', '...nn...', '...g....'],
}
export function sprite(name, px = 6) {
  const rows = SPRITES[name] || SPRITES.lantern
  const svg = h('svg:svg', { class: `sprite sprite-${name}`, width: rows[0].length * px, height: rows.length * px, viewBox: `0 0 ${rows[0].length} ${rows.length}`, 'shape-rendering': 'crispEdges', 'aria-hidden': 'true' })
  rows.forEach((row, y) => [...row].forEach((ch, x) => { if (SPRITE_INK[ch]) svg.append(h('svg:rect', { x, y, width: 1.02, height: 1.02, fill: SPRITE_INK[ch] })) }))
  return svg
}
const spriteFor = (title) => (/plan|slot|schedule|disruption|unload|arriv|task/i.test(title) ? 'van' : /request|help|update|notif|nothing/i.test(title) ? 'lantern' : 'stall')
export const empty = (title, text) => h('div', { class: 'empty' }, sprite(spriteFor(title)), h('h3', null, title), text && h('p', { class: 'muted' }, text))

// Initials in a coloured circle; the colour comes from the name so it stays the same.
const AV = [['#18234d', '#fff'], ['#f4a91f', '#0f1736'], ['#ee6c4d', '#fff'], ['#3a6fd6', '#fff'], ['#1d936a', '#fff'], ['#7a5bd6', '#fff']]
export function avatar(name = '?') {
  const n = [...name].reduce((a, ch) => (a * 31 + ch.charCodeAt(0)) >>> 0, 7)
  const [bg, fg] = AV[n % AV.length]
  const letters = name.split(/\s+/).filter((w) => /^[\p{L}\p{N}]/u.test(w)).slice(0, 2).map((w) => w[0]).join('').toUpperCase()
  return h('span', { class: 'avatar', style: `--av:${bg};--avf:${fg}`, 'aria-hidden': 'true' }, letters || '?')
}

// Progress ring for a running task; motion.js keeps it moving between refreshes.
export function ring(startIso, endIso, label) {
  const svg = h('svg:svg', { class: 'ring', viewBox: '0 0 44 44', 'data-start': startIso, 'data-end': endIso, role: 'img', 'aria-label': label })
  svg.append(h('svg:circle', { cx: 22, cy: 22, r: 18, class: 'ring-track' }), h('svg:circle', { cx: 22, cy: 22, r: 18, class: 'ring-bar', 'stroke-dasharray': '113.1', 'stroke-dashoffset': '113.1' }),
    h('svg:text', { x: 22, y: 23, 'text-anchor': 'middle', 'dominant-baseline': 'central', class: 'ring-text' }, ''))
  return svg
}

// Half-circle gauge for a percentage; nothing is drawn when there is no data.
export function gauge(pct, label) {
  const v = pct == null ? null : Math.max(0, Math.min(100, Number(pct)))
  const arc = 'M8 46a38 38 0 0 1 76 0'
  return h('div', { class: 'gauge card' },
    h('svg:svg', { viewBox: '0 0 92 52', 'aria-hidden': 'true' },
      h('svg:path', { d: arc, class: 'g-track' }),
      v != null && h('svg:path', { d: arc, class: 'g-bar', pathLength: 100, style: `--v:${v}` })),
    h('b', null, v == null ? 'No data' : `${v}%`), h('span', null, label))
}

// Donut of counts by status, with a legend that names every part.
export function donut(entries, colours) {
  const total = entries.reduce((a, [, n]) => a + n, 0) || 1
  let acc = 0
  const svg = h('svg:svg', { viewBox: '0 0 42 42', class: 'donut', 'aria-hidden': 'true' }, h('svg:circle', { cx: 21, cy: 21, r: 15.9, class: 'd-track' }))
  entries.forEach(([k, n], i) => {
    const part = (n / total) * 100
    svg.append(h('svg:circle', { cx: 21, cy: 21, r: 15.9, class: 'd-part', pathLength: 100, stroke: colours[k] || '#c2c8da', 'stroke-dasharray': `${Math.max(0, part - 0.6)} ${100 - part + 0.6}`, 'stroke-dashoffset': 25 - acc, style: `--i:${i}` }))
    acc += part
  })
  svg.append(h('svg:text', { x: 21, y: 20, 'text-anchor': 'middle', class: 'd-total' }, String(entries.reduce((a, [, n]) => a + n, 0))), h('svg:text', { x: 21, y: 26.5, 'text-anchor': 'middle', class: 'd-label' }, 'vendors'))
  return h('div', { class: 'card donut-card' }, svg,
    h('ul', { class: 'legend' }, entries.map(([k, n]) => h('li', null, h('i', { style: `background:${colours[k] || '#c2c8da'}` }), h('span', null, words(k)), h('b', null, n)))))
}

// Outline icons, drawn on a 24-unit grid. Decorative unless given a label.
const ICONS = {
  overview: 'M3 13h8V3H3zM13 21h8V11h-8zM3 21h8v-6H3zM13 3v6h8V3z',
  venue: 'M9 4 3 6v14l6-2 6 2 6-2V4l-6 2-6-2zM9 4v14M15 6v14',
  vendors: 'M4 9h16l-1-5H5zM5 9v11h14V9M9 20v-6h6v6M4 9a2.7 2.7 0 0 0 5.3 0 2.7 2.7 0 0 0 5.4 0 2.7 2.7 0 0 0 5.3 0',
  volunteers: 'M16 20v-1.5a3.5 3.5 0 0 0-3.5-3.5h-5A3.5 3.5 0 0 0 4 18.5V20M10 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM20 20v-1.5a3.5 3.5 0 0 0-2.6-3.4M15 4.2a3.5 3.5 0 0 1 0 6.6',
  allocation: 'M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 17h6M17 14v6',
  auction: 'M14 4l6 6M12 6l6 6M9 9l6 6-3 3-6-6zM4 20l5-5M3 21h8',
  schedule: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4M8 14h3M8 17h6',
  live: 'M3 12h4l3-8 4 16 3-8h4',
  disruptions: 'M12 3 2 20h20zM12 10v4M12 17v.5',
  assistance: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM5.6 5.6l3.6 3.6M14.8 14.8l3.6 3.6M18.4 5.6l-3.6 3.6M9.2 14.8l-3.6 3.6',
  analytics: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  bell: 'M6 9a6 6 0 0 1 12 0c0 6 2.5 8 2.5 8h-17S6 15 6 9zM10 20a2 2 0 0 0 4 0',
  back: 'M15 18l-6-6 6-6',
  account: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0',
  out: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11',
  menu: 'M4 7h16M4 12h16M4 17h16',
  close: 'M6 6l12 12M18 6 6 18',
  check: 'M5 12l5 5 9-10',
  chevron: 'M9 6l6 6-6 6',
  refresh: 'M20 12a8 8 0 1 1-2.3-5.6M20 4v5h-5',
  alert: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8v5M12 16v.5',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5M12 8v.5',
  flag: 'M5 21V4M5 4h11l-2 4 2 4H5',
  truck: 'M2 6h12v10H2zM14 10h4l3 3v3h-7M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z',
  home: 'M3 11l9-7 9 7M5 9.5V20h14V9.5M10 20v-6h4v6',
  stall: 'M4 9h16l-1-5H5zM5 9v11h14V9M10 20v-5h4v5',
  tasks: 'M9 6h11M9 12h11M9 18h11M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2',
  clock: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2',
  pin: 'M12 21s7-6.3 7-12a7 7 0 0 0-14 0c0 5.7 7 12 7 12zM12 11.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  plus: 'M12 5v14M5 12h14',
  search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
}
// Phone shortcuts: a grid of big icon tiles.
export const tiles = (items) => h('nav', { class: 'tiles', 'aria-label': 'Shortcuts' }, items.filter(Boolean).map(([href, label, name, sub]) =>
  h('a', { class: 'tile-link', href }, h('span', { class: 'tile-ic' }, icon(name)), h('b', null, label), sub && h('small', null, sub))))
// A row of steps showing how far along someone is.
export const journey = (names, at) => h('ol', { class: 'journey', 'aria-label': 'Your progress' }, names.map((n, i) =>
  h('li', { class: i < at ? 'done' : i === at ? 'now' : '', 'aria-current': i === at ? 'step' : null }, h('i', null, i < at ? icon('check') : String(i + 1)), h('span', null, n))))
export const icon = (name, label) => {
  const svg = h('svg:svg', { class: 'icon', viewBox: '0 0 24 24', 'aria-hidden': label ? null : 'true', role: label ? 'img' : null, 'aria-label': label || null })
  svg.append(h('svg:path', { d: ICONS[name] || ICONS.info }))
  return svg
}

// Grey placeholder lines while something loads.
export const skeleton = (lines = 3, height = 14) => h('div', { class: 'stack', style: 'gap:10px', 'aria-hidden': 'true' },
  Array.from({ length: lines }, (_, i) => h('div', { class: 'skel', style: `height:${height}px;width:${i === lines - 1 ? 60 : 100}%` })))

export function toast(message, bad) {
  const t = h('div', { class: bad ? 'toast bad' : 'toast', role: bad ? 'alert' : 'status' }, icon(bad ? 'alert' : 'check'), h('span', null, message))
  document.getElementById('toasts').append(t)
  setTimeout(() => t.remove(), bad ? 7000 : 3500)
}

// The server names the field it rejected; say it the way the screen does.
const LABELS = {
  base_fee_paise: 'Standard stall fee', fee: 'Standard stall fee', min_increment_paise: 'Minimum raise', inc: 'Minimum raise', amount_paise: 'Bid amount',
  required_width_m: 'Stall width', required_length_m: 'Stall depth', eta_at: 'Expected arrival', unload_min: 'Unloading time', setup_min: 'Setup time',
  setup_start_at: 'Setup starts', load_in_end_at: 'Load-in cutoff', opening_at: 'Gates open', end_at: 'Event ends', shift_start_at: 'Shift starts', shift_end_at: 'Shift ends',
  contact_phone: 'Phone', width_m: 'Width', height_m: 'Depth', x_m: 'X position', y_m: 'Y position', rotation_deg: 'Turn',
}
const fieldOf = (path) => String(path || '').split('.').filter((p) => p !== 'body' && p !== 'query')
const labelOf = (path) => {
  const parts = fieldOf(path), last = parts.at(-1)
  const name = LABELS[last] || (last && !/^\d+$/.test(last) ? words(last) : 'This form')
  return parts[0] === 'elements' && parts.length > 2 ? `Venue item ${Number(parts[1]) + 1}, ${name.toLowerCase()}` : name
}
const reasonOf = (text) => String(text || 'is not valid').replace(/[a-z]+(_[a-z]+)+/g, (key) => (LABELS[key] || words(key)).toLowerCase()).replace(/^Value error, /, '').replace(/^Field required$/, 'This is required').replace(/^Input should/, 'Should')

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1)

export function explain(error) {
  const d = error.details
  if (error.status >= 500) return 'StallFlow had a problem on its side, not with what you entered. Try again in a minute.'
  if (error.status === 429) return 'Too many tries in a short time. Wait a minute, then try again.'
  if (d?.issues?.some((x) => x.field)) return d.issues.slice(0, 4).map((x) => (fieldOf(x.field).length ? `${labelOf(x.field)}: ` : '') + capital(reasonOf(x.reason))).join('. ')
  const list = d?.blockers || d?.issues || (Array.isArray(d?.errors) ? d.errors : null) || d?.reasons
  if (!list?.length) return error.message || 'Something went wrong. Try again.'
  return `${error.message} ${list.slice(0, 4).map((x) => (typeof x === 'string' ? words(x) : x.message || words(x.code))).join(' · ')}`
}

// Puts each reason under the box it belongs to, in the dialog if one is open.
function markFields(error) {
  const scope = [...document.querySelectorAll('dialog[open]')].at(-1) || document.querySelector('main') || document.body
  for (const issue of error.details?.issues || []) {
    const name = fieldOf(issue.field).at(-1)
    const input = name && scope.querySelector(`[name="${{ base_fee_paise: 'fee', min_increment_paise: 'inc', amount_paise: 'amount' }[name] || name}"]`)
    if (!input || input.getAttribute('aria-invalid')) continue
    const note = h('small', { class: 'err' }, reasonOf(issue.reason))
    input.setAttribute('aria-invalid', 'true')
    input.after(note)
    input.addEventListener('input', () => { input.removeAttribute('aria-invalid'); note.remove() }, { once: true })
  }
}

export let refresh = () => {}
export const onRefresh = (fn) => { refresh = fn }
// Reloads the current screen without moving the page.
export const reload = () => refresh()

// Runs an action with its button disabled, shows the outcome, then reloads the view.
export async function run(fn, done, button) {
  if (button) { button.disabled = true; button.setAttribute('aria-busy', 'true') }
  try {
    const result = await fn()
    if (done) toast(done)
    await refresh()
    return result ?? true
  } catch (error) {
    toast(explain(error), true)
    markFields(error)
    return false
  } finally {
    if (button) { button.disabled = false; button.removeAttribute('aria-busy') }
  }
}

export const btn = (label, onclick, cls = '', extra = {}) => h('button', { type: 'button', class: `btn ${cls}`, onclick: (e) => onclick(e.currentTarget), ...extra }, label)

// Field spec: [name, label, type, options]. options: {value, choices, required, hint, full, step, min}
export function fieldset(specs) {
  const inputs = {}
  // Something added from one list appears in every other list of the same kind in this form.
  const peers = []
  const shared = (create, add) => {
    peers.push({ label: create.label, add })
    return { label: create.label, run: async () => {
      const made = await create.run()
      if (made) for (const p of peers) if (p.label === create.label && p.add !== add) p.add(...made)
      return made
    } }
  }
  const nodes = specs.map(([name, label, type = 'text', o = {}]) => {
    let input
    if (type === 'many') {
      // Any number of choices as tick boxes.
      const box = (value, text, on) => { const c = h('input', { type: 'checkbox', value }); c.checked = on; return h('label', { class: 'check' }, c, text) }
      input = h('div', { class: 'row', name }, (o.choices || []).map(([v, t]) => box(v, t, (o.value || []).includes(v))))
      inputs[name] = [input, type]
      const create = o.create && shared(o.create, (v, t) => input.append(box(v, t, false)))
      return h('div', { class: 'field full' }, label, input, create && btn(`+ ${create.label}`, async () => { const made = await create.run(); if (made) input.append(box(made[0], made[1], true)) }, 'link'))
    }
    if (type === 'select') input = h('select', { name, value: o.value ?? '', required: o.required }, (o.choices || []).map((c) => (Array.isArray(c) ? h('option', { value: c[0] }, c[1]) : h('option', { value: c }, words(c)))))
    else if (type === 'textarea') input = h('textarea', { name, rows: 3, required: o.required }, o.value ?? '')
    else input = h('input', { name, type, value: type === 'checkbox' ? null : o.value ?? '', required: o.required, step: o.step, min: o.min, maxlength: o.max, accept: o.accept })
    if (type === 'checkbox') input.checked = !!o.value
    inputs[name] = [input, type]
    if (type === 'select' && o.create) {
      const create = shared(o.create, (v, t) => input.querySelector('option[value="__new"]').before(h('option', { value: v }, t)))
      addable(input, create.label, create.run)
    }
    return type === 'checkbox'
      ? h('label', { class: `check ${o.full ? 'full' : ''}` }, input, label)
      : h('label', { class: `field ${o.full ? 'full' : ''}` }, label, input, o.hint && h('small', null, o.hint))
  })
  const read = () => Object.fromEntries(Object.entries(inputs).map(([name, [input, type]]) => {
    if (type === 'checkbox') return [name, input.checked]
    if (type === 'many') return [name, [...input.querySelectorAll('input:checked')].map((c) => c.value)]
    if (type === 'file') return [name, input.files[0]]
    const v = input.value.trim()
    if (v === '') return [name, null]
    if (type === 'number') return [name, Number(v)]
    if (type === 'datetime-local') return [name, fromInput(v)]
    return [name, v]
  }))
  return { nodes, read, inputs }
}

export function form(specs, submitLabel, onSubmit, extra) {
  const f = fieldset(specs)
  const submit = h('button', { type: 'submit', class: 'btn solid' }, submitLabel)
  return h('form', { class: 'stack', onsubmit: async (e) => { e.preventDefault(); await run(() => onSubmit(f.read()), null, submit) } },
    h('div', { class: 'fields' }, f.nodes), h('div', { class: 'row between' }, extra || h('span'), submit))
}

// One dialog system for every screen. `side: true` opens it as a slide-over drawer.
export function modal(title, ...content) {
  const opts = content[0] && !(content[0] instanceof Node) && typeof content[0] === 'object' && 'side' in content[0] ? content.shift() : {}
  const d = h('dialog', { 'aria-label': title, class: opts.side ? 'drawer' : null })
  const close = () => d.close()
  d.append(h('div', { class: 'stack' },
    h('div', { class: 'row between dlg-head' }, h('h2', null, title), btn(icon('close', 'Close'), close, 'ghost sm icon-only', { 'aria-label': 'Close' })),
    content))
  d.addEventListener('close', () => d.remove())
  document.body.append(d)
  d.showModal()
  return close
}
export const drawer = (title, ...content) => modal(title, { side: true }, ...content)

// A confirmation that resolves true or false; never runs the action itself.
export function confirmed(title, body, action = 'Confirm', danger = false) {
  return new Promise((resolve) => {
    let answer = false
    const yes = btn(action, () => { answer = true; close() }, danger ? 'danger solid' : 'solid')
    const close = modal(title, body && h('p', null, body), h('div', { class: 'row', style: 'justify-content:flex-end' }, btn('Cancel', () => close()), yes))
    yes.closest('dialog').addEventListener('close', () => resolve(answer))
    yes.focus()
  })
}

// Modal with a form; closes itself when the call succeeds.
export function ask(title, specs, submitLabel, onSubmit, intro) {
  let close = () => {}
  const body = form(specs, submitLabel, async (values) => { const r = await onSubmit(values); close(); return r })
  close = modal(title, intro && h('p', { class: 'muted' }, intro), body)
  return close
}

// A small "add it here" dialog. Gives back [value, label], or null if closed. It does not
// reload the page underneath, so whatever is half filled in there stays.
export function quick(title, specs, create) {
  return new Promise((resolve) => {
    let made = null
    const f = fieldset(specs)
    const submit = h('button', { type: 'submit', class: 'btn solid' }, 'Add')
    const body = h('form', { class: 'stack', onsubmit: async (e) => {
      e.preventDefault(); e.stopPropagation()
      submit.disabled = true
      try { made = await create(f.read()); close() } catch (error) { toast(explain(error), true); markFields(error) } finally { submit.disabled = false }
    } }, h('div', { class: 'fields' }, f.nodes), h('div', { class: 'row' }, submit))
    const close = modal(title, body)
    body.closest('dialog').addEventListener('close', () => resolve(made))
  })
}

// Puts "+ Add new" at the bottom of a list, so nobody has to leave the screen to create one.
export function addable(select, label, create) {
  const more = h('option', { value: '__new' }, `+ ${label}`)
  select.append(more)
  let last = select.value === '__new' ? '' : select.value
  select.addEventListener('change', async (event) => {
    if (select.value !== '__new') { last = select.value; return }
    event.stopImmediatePropagation()
    select.value = last
    const made = await create()
    if (!made) return
    more.before(h('option', { value: made[0] }, made[1]))
    select.value = last = made[0]
    select.dispatchEvent(new Event('change', { bubbles: true }))
  }, { capture: true }) // ahead of the list's own handler, so "add new" is never taken as a choice
  return select
}

export const logo = () => {
  const svg = h('svg:svg', { width: 30, height: 30, viewBox: '0 0 16 16', 'shape-rendering': 'crispEdges', 'aria-hidden': 'true' })
  const r = (x, y, w, ht, fill) => svg.append(h('svg:rect', { x, y, width: w, height: ht, fill }))
  r(0, 0, 16, 16, '#23356b'); r(3, 2, 10, 1, '#e8792b'); r(2, 3, 12, 2, '#e8792b')
  for (let i = 0; i < 6; i++) r(2 + i * 2, 5, 2, 2, i % 2 ? '#e8792b' : '#f8eedb')
  r(3, 8, 10, 5, '#f8eedb'); r(5, 9, 6, 4, '#8c3a26'); r(2, 13, 12, 1, '#f2c14e')
  return svg
}
export const brand = (href) => h('a', { class: 'brand rz', href }, logo(), 'StallFlow')
