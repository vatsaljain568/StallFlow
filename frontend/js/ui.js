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

export const page = (title, sub, ...actions) => h('div', { class: 'row between rule' },
  h('div', null, h('h1', null, title), sub && h('p', { class: 'muted' }, sub)),
  h('div', { class: 'row' }, actions))

export const table = (heads, rows, emptyText) => (rows.length
  ? h('div', { class: 'table' }, h('table', null,
    h('thead', null, h('tr', null, heads.map((x) => h('th', null, x)))),
    h('tbody', null, rows.map((r) => h('tr', null, r.map((c) => h('td', null, c)))))))
  : empty(emptyText || 'Nothing here yet'))
export const empty = (title, text) => h('div', { class: 'empty' }, h('h3', null, title), text && h('p', { class: 'muted' }, text))

export function toast(message, bad) {
  const t = h('div', { class: bad ? 'toast bad' : 'toast', role: bad ? 'alert' : 'status' }, message)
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
  if (button) button.disabled = true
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
    if (button) button.disabled = false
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

export function modal(title, ...content) {
  const d = h('dialog', { 'aria-label': title })
  const close = () => d.close()
  d.append(h('div', { class: 'stack' }, h('div', { class: 'row between' }, h('h2', null, title), btn('Close', close, 'link')), content))
  d.addEventListener('close', () => d.remove())
  document.body.append(d)
  d.showModal()
  return close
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
