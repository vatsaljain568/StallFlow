// Venue builder: draw in metres, save a draft, publish a version. Frozen after allocation.
import { api, all } from './api.js'
import { h, btn, page, empty, ask, modal, run, toast, explain, addable, table, words, when, fieldset, toInput, confirmed } from './ui.js'
import { planSvg, KINDS } from './plan.js'
import { scene3d } from './venue3d.js'
import { newZone } from './quick.js'
import { CATEGORIES, VEHICLES } from './org-setup.js'

const SIZE = { STALL: [3, 3], LOADING_BAY: [6, 4], ENTRANCE: [5, 3], EXIT: [5, 3], WAITING_AREA: [8, 4], FOOD_COURT: [10, 8], VOLUNTEER_HQ: [6, 5], WALKWAY: [16, 3], OBSTACLE: [3, 3] }
const snap = (v) => Math.round(v * 2) / 2

function nextCode(elements, kind) {
  const prefix = kind === 'STALL' ? 'S' : kind === 'LOADING_BAY' ? 'B' : kind.slice(0, 4)
  let i = 1
  while (elements.some((e) => e.code === `${prefix}${String(i).padStart(2, '0')}`)) i++
  return `${prefix}${String(i).padStart(2, '0')}`
}

export async function venueView(ctx) {
  const [draft, zones, published, ops] = await Promise.all([api('GET', `${ctx.base}/venue/draft`), api('GET', `${ctx.base}/zones`), api('GET', `${ctx.base}/venue`).catch(() => null), api('GET', `${ctx.base}/operations`)])
  const editable = ['DRAFT', 'ONBOARDING'].includes(ctx.event.stage)
  const layout = structuredClone(draft.layout || { width_m: 40, height_m: 30, grid_increment_m: 0.5, elements: [] })
  let selected = null, issues = draft.issues || [], mode = 'plan', changed = false
  let timer = null, saving = null, failed = false
  // Undo keeps whole copies of the layout; a venue is small enough for that.
  const history = [], redone = []
  let last = JSON.stringify(layout)
  let revision = draft.draft_revision
  const canvas = h('div', { class: 'vb-wrap' }), side = h('div', { class: 'flat stack' }), status = h('p', { class: 'muted', role: 'status' }), problems = h('div')
  const current = () => layout.elements.find((e) => e.id === selected)
  const schedule = () => { clearTimeout(timer); timer = setTimeout(save, 800) }
  const commit = () => {
    const now = JSON.stringify(layout)
    if (now === last) return
    history.push(last); if (history.length > 100) history.shift()
    redone.length = 0; last = now; changed = true
    schedule()
  }
  const touch = () => { commit(); draw() }
  const travel = (from, to) => {
    if (!from.length) return
    to.push(last); last = from.pop()
    Object.assign(layout, JSON.parse(last))
    if (!current()) selected = null
    changed = true; schedule(); draw()
  }
  const undo = () => travel(history, redone)
  const redo = () => travel(redone, history)
  // The builder saves itself, so a background update must not reload it or ask to.
  ctx.quiet = () => editable

  const bad = () => new Set(issues.flatMap((i) => i.element_ids || []))

  // ── The map: a camera over the ground, in metres. Scroll or pinch to zoom, drag empty space to pan.
  const layer = h('div', { class: 'vb-layer' })
  const zoomLabel = h('button', { type: 'button', class: 'vb-zoom', title: 'Fit the ground to the view' })
  const stage = h('div', { class: 'vb-stage', tabindex: 0, 'aria-label': 'Venue map. Scroll or pinch to zoom; drag empty space to move around.' }, layer,
    h('div', { class: 'vb-tools' },
      btn('−', () => zoomBy(1 / 1.25), 'sm ghost icon-only', { 'aria-label': 'Zoom out', title: 'Zoom out (−)' }), zoomLabel,
      btn('+', () => zoomBy(1.25), 'sm ghost icon-only', { 'aria-label': 'Zoom in', title: 'Zoom in (+)' }),
      h('span', { class: 'vb-sep' }), btn('Fit', () => { fit(); drawCanvas() }, 'sm ghost', { title: 'Fit the ground (0)' })),
    h('div', { class: 'vb-hint small' }, editable ? 'Scroll to zoom · drag empty space to move · drag the square handles to resize' : 'Scroll to zoom · drag to move around'))
  zoomLabel.addEventListener('click', () => { fit(); drawCanvas() })
  let cam = null, fitS = 1
  const view = () => (editable ? layout : published || layout)
  const size = () => [stage.clientWidth || 800, stage.clientHeight || 520]
  function fit() {
    const [W, H] = size(), g = view()
    fitS = Math.max((g.width_m * 1.12) / W, (g.height_m * 1.18) / H)
    cam = { s: fitS, x: g.width_m / 2 - (W * fitS) / 2, y: g.height_m / 2 - (H * fitS) / 2, auto: true }
  }
  function applyCam(svg = layer.querySelector('svg')) {
    if (!svg) return
    if (!cam) fit()
    const [W, H] = size()
    svg.setAttribute('viewBox', `${cam.x} ${cam.y} ${W * cam.s} ${H * cam.s}`)
    zoomLabel.textContent = `${Math.round((fitS / cam.s) * 100)}%`
  }
  function zoomBy(factor, px, py) {
    if (!cam) fit()
    const [W, H] = size()
    px ??= W / 2; py ??= H / 2
    const mx = cam.x + px * cam.s, my = cam.y + py * cam.s
    const s = Math.min(fitS * 3, Math.max(fitS / 16, cam.s / factor))
    cam = { s, x: mx - px * s, y: my - py * s }
    drawCanvas()
  }
  stage.addEventListener('wheel', (ev) => {
    if (mode !== 'plan') return
    ev.preventDefault()
    const r = stage.getBoundingClientRect()
    zoomBy(Math.exp(-ev.deltaY * (ev.ctrlKey ? 0.01 : 0.0015)), ev.clientX - r.left, ev.clientY - r.top)
  }, { passive: false })
  // Until someone zooms or pans, keep the ground fitted to whatever size the map ends up.
  new ResizeObserver(() => { if (!stage.isConnected) return; if (!cam || cam.auto) { fit(); drawCanvas() } else applyCam() }).observe(stage)

  function drawCanvas() {
    if (mode === '3d') {
      canvas.replaceChildren(scene3d(editable ? layout : published, { zones: zones.items }))
      return
    }
    if (canvas.firstChild !== stage) canvas.replaceChildren(stage)
    const source = view()
    const flagged = bad()
    const svg = planSvg(source, { selected, fill: (e) => (flagged.has(e.id) ? '#f08a9e' : null) })
    svg.setAttribute('preserveAspectRatio', 'xMidYMid meet')
    if (!cam) { layer.replaceChildren(svg); fit() }
    const px = (n) => n * cam.s // a size that stays n screen pixels at any zoom
    // The ground itself, drawn under the grid, with its size written at the corner.
    svg.prepend(h('svg:rect', { x: 0, y: 0, width: source.width_m, height: source.height_m, class: 'vb-ground' }))
    svg.append(h('svg:text', { x: source.width_m, y: source.height_m + px(18), 'text-anchor': 'end', class: `vb-dims${gesture === 'ground' ? ' live' : ''}`, 'font-size': px(gesture === 'ground' ? 14 : 12) }, `${source.width_m} × ${source.height_m} m`))
    if (editable) {
      const e = current()
      const g = e && svg.querySelector(`[data-id="${e.id}"]`)
      if (g) for (const hx of [0, 0.5, 1]) for (const hy of [0, 0.5, 1]) {
        if (hx === 0.5 && hy === 0.5) continue
        const cursor = hx === 0.5 ? 'ns' : hy === 0.5 ? 'ew' : (hx === hy ? 'nwse' : 'nesw')
        g.append(h('svg:rect', { x: e.x_m + hx * e.width_m - px(5), y: e.y_m + hy * e.height_m - px(5), width: px(10), height: px(10), rx: px(2), class: 'vb-handle', 'data-h': `${hx},${hy}`, style: `cursor:${cursor}-resize`, 'stroke-width': px(1.5) }))
      }
      // Dimension lines along the top and left sides; they follow the item's turn and update while it changes.
      if (g) {
        const live = gesture === 'resize' ? ' live' : ''
        const tag = (x, y, text) => {
          const w = px(text.length * 6.6 + 12), ht = px(18)
          return h('svg:g', { class: `vb-tag${live}` }, h('svg:rect', { x: x - w / 2, y: y - ht / 2, width: w, height: ht, rx: px(9) }),
            h('svg:text', { x, y, 'text-anchor': 'middle', 'dominant-baseline': 'central', 'font-size': px(11) }, text))
        }
        const off = px(16), tick = px(4)
        const top = e.y_m - off, left = e.x_m - off
        g.append(h('svg:g', { class: `vb-dim${live}`, 'stroke-width': px(1.2) },
          h('svg:path', { d: `M${e.x_m} ${top}H${e.x_m + e.width_m}M${e.x_m} ${top - tick}v${tick * 2}M${e.x_m + e.width_m} ${top - tick}v${tick * 2}` }),
          h('svg:path', { d: `M${left} ${e.y_m}V${e.y_m + e.height_m}M${left - tick} ${e.y_m}h${tick * 2}M${left - tick} ${e.y_m + e.height_m}h${tick * 2}` })),
          tag(e.x_m + e.width_m / 2, top, `${e.width_m} m`), tag(left, e.y_m + e.height_m / 2, `${e.height_m} m`))
        if (gesture === 'move') g.append(tag(e.x_m + e.width_m / 2, e.y_m + e.height_m + px(18), `x ${e.x_m} · y ${e.y_m} m`))
      }
      // Handles on the ground's right edge, bottom edge and corner change its size.
      for (const [gx, gy, cursor] of [[1, 0.5, 'ew'], [0.5, 1, 'ns'], [1, 1, 'nwse']])
        svg.append(h('svg:rect', { x: source.width_m * gx - px(6), y: source.height_m * gy - px(6), width: px(12), height: px(12), rx: px(6), class: 'vb-ghandle', 'data-g': `${gx},${gy}`, style: `cursor:${cursor}-resize`, 'stroke-width': px(2) }))
    }
    wire(svg)
    layer.replaceChildren(svg)
    applyCam(svg)
  }

  // One pointer system for the map: resize, move, pan and pinch.
  const pointers = new Map()
  let gesture = null // 'move', 'resize' or 'ground' while a drag is changing something
  let pinch = null
  function wire(svg) {
    const at = (event) => new DOMPoint(event.clientX, event.clientY).matrixTransform(layer.querySelector('svg').getScreenCTM().inverse())
    svg.addEventListener('pointerdown', (ev) => {
      if (ev.button > 1) return
      pointers.set(ev.pointerId, ev)
      if (pointers.size === 2) {
        const [a, b] = [...pointers.values()]
        pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY), s: cam.s }
        return
      }
      const start = at(ev)
      const handle = ev.target.closest('[data-h]'), ghandle = ev.target.closest('[data-g]')
      const id = editable && ev.button === 0 ? ev.target.closest('[data-id]')?.dataset.id : null
      let move, moved = false
      if (editable && ghandle) {
        const [gx, gy] = ghandle.dataset.g.split(',').map(Number)
        move = (m) => {
          const p = at(m)
          const w = gx === 1 ? Math.max(5, Math.round(p.x)) : layout.width_m, d = gy === 1 ? Math.max(5, Math.round(p.y)) : layout.height_m
          if (w === layout.width_m && d === layout.height_m) return
          layout.width_m = w; layout.height_m = d; changed = true; gesture = 'ground'; drawCanvas(); syncSide()
        }
      } else if (editable && handle && current()) {
        const e = current(), [hx, hy] = handle.dataset.h.split(',').map(Number)
        const a = ((e.rotation_deg || 0) * Math.PI) / 180, cos = Math.cos(a), sin = Math.sin(a)
        const o = { w: e.width_m, h: e.height_m, cx: e.x_m + e.width_m / 2, cy: e.y_m + e.height_m / 2 }
        move = (m) => {
          const p = at(m), dx = p.x - start.x, dy = p.y - start.y
          // Work in the element's own turned axes, keeping the opposite side where it was.
          const lx = dx * cos + dy * sin, ly = -dx * sin + dy * cos
          let l = -o.w / 2, r = o.w / 2, t = -o.h / 2, b = o.h / 2
          if (hx === 0) l = Math.min(r - 0.5, l + lx); if (hx === 1) r = Math.max(l + 0.5, r + lx)
          if (hy === 0) t = Math.min(b - 0.5, t + ly); if (hy === 1) b = Math.max(t + 0.5, b + ly)
          const w = snap(r - l), d = snap(b - t)
          if (hx === 0) l = r - w; else r = l + w
          if (hy === 0) t = b - d; else b = t + d
          const mx = (l + r) / 2, my = (t + b) / 2
          const cx = o.cx + mx * cos - my * sin, cy = o.cy + mx * sin + my * cos
          const x = snap(cx - w / 2), y = snap(cy - d / 2)
          if (w === e.width_m && d === e.height_m && x === e.x_m && y === e.y_m) return
          Object.assign(e, { width_m: w, height_m: d, x_m: x, y_m: y }); changed = true; gesture = 'resize'; drawCanvas(); syncSide()
        }
      } else if (id) {
        selected = id
        const e = current()
        drawCanvas(); drawSide()
        const origin = [e.x_m, e.y_m]
        move = (m) => {
          const p = at(m)
          const x = snap(Math.max(0, Math.min(layout.width_m - e.width_m, origin[0] + p.x - start.x)))
          const y = snap(Math.max(0, Math.min(layout.height_m - e.height_m, origin[1] + p.y - start.y)))
          if (x === e.x_m && y === e.y_m) return
          e.x_m = x; e.y_m = y; changed = true; gesture = 'move'; drawCanvas(); syncSide()
        }
      } else {
        // Empty space: pan. A click without movement clears the selection.
        const c0 = { ...cam }, sx = ev.clientX, sy = ev.clientY
        stage.classList.add('panning')
        move = (m) => {
          if (Math.abs(m.clientX - sx) + Math.abs(m.clientY - sy) > 3) moved = true
          cam = { ...c0, auto: false, x: c0.x - (m.clientX - sx) * c0.s, y: c0.y - (m.clientY - sy) * c0.s }
          applyCam()
        }
        move.pan = true
      }
      const onMove = (m) => {
        if (pointers.has(m.pointerId)) pointers.set(m.pointerId, m)
        if (pinch && pointers.size === 2) {
          const [a, b] = [...pointers.values()], r = stage.getBoundingClientRect()
          const d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY)
          const target = pinch.s * (pinch.d / Math.max(1, d))
          zoomBy(cam.s / target, (a.clientX + b.clientX) / 2 - r.left, (a.clientY + b.clientY) / 2 - r.top)
          return
        }
        if (!pinch) move(m)
      }
      const up = (u) => {
        pointers.delete(u.pointerId)
        if (pointers.size) return
        pinch = null
        removeEventListener('pointermove', onMove); removeEventListener('pointerup', up); removeEventListener('pointercancel', up)
        stage.classList.remove('panning')
        if (gesture) { gesture = null; drawCanvas() }
        if (move.pan) {
          if (!moved && editable && selected) { selected = null; drawCanvas(); drawSide() }
          return
        }
        commit(); drawSide(); drawStatus()
      }
      addEventListener('pointermove', onMove); addEventListener('pointerup', up); addEventListener('pointercancel', up)
    })
  }

  // Keeps the panel's numbers in step with a drag, without rebuilding the panel.
  function syncSide() {
    const e = current()
    for (const input of side.querySelectorAll('[data-key]')) if (e && input !== document.activeElement) input.value = e[input.dataset.key] ?? 0
    for (const input of side.querySelectorAll('[data-ground]')) if (input !== document.activeElement) input.value = layout[input.dataset.ground]
  }
  const number = (label, key, step = 0.5, min = 0) => {
    const e = current()
    return h('label', { class: 'field' }, label, h('input', { type: 'number', step, min, value: e[key] ?? 0, 'data-key': key, onchange: (x) => { e[key] = Number(x.target.value); touch() } }))
  }
  const flag = (label, get, set) => { const box = h('input', { type: 'checkbox', onchange: () => { set(box.checked); touch() } }); box.checked = get; return h('label', { class: 'check' }, box, label) }
  const pick = (label, value, choices, set) => h('label', { class: 'field' }, label, h('select', { value: value ?? '', onchange: (x) => { set(x.target.value); touch() } }, choices.map(([v, t]) => h('option', { value: v }, t))))

  function drawProblems() {
    problems.replaceChildren(issues.length
      ? h('div', null, h('h3', null, `${issues.length} issue(s) to fix`), issues.slice(0, 8).map((i) => h('p', { class: 'small' }, `${(i.element_ids || []).map((id) => layout.elements.find((x) => x.id === id)?.code).filter(Boolean).join(' + ')} ${i.message}`)))
      : h('p', { class: 'small muted' }, 'No issues found.'))
  }

  function drawSide() {
    const e = current()
    drawProblems()
    if (!e || !editable) {
      side.replaceChildren(editable ? h('p', null, 'Add an element, then drag it. Select one to resize it with its handles; arrow keys nudge it. Drag the round handles on the ground’s edge to change its size. + and − zoom, 0 fits. ⌘Z or Ctrl+Z undoes.') : h('p', null, 'The published layout.'), editable ? problems : '',
        ...(editable ? [h('div', { class: 'fields' }, [['Ground width (m)', 'width_m'], ['Ground depth (m)', 'height_m']].map(([label, key]) => h('label', { class: 'field' }, label, h('input', { type: 'number', min: 5, step: 1, value: layout[key], 'data-ground': key, onchange: (x) => { layout[key] = Number(x.target.value); touch() } }))))] : []))
      return
    }
    const p = (e.properties ||= {})
    side.replaceChildren(
      h('h3', null, `${words(e.kind)} ${e.code || ''}`),
      h('label', { class: 'field' }, 'Code', h('input', { value: e.code || '', onchange: (x) => { e.code = x.target.value; touch() } })),
      h('div', { class: 'fields' }, number('X (m)', 'x_m'), number('Y (m)', 'y_m'), number('Width (m)', 'width_m', 0.5, 0.5), number('Depth (m)', 'height_m', 0.5, 0.5), number('Turn (degrees)', 'rotation_deg', 1, 0)),
      btn('Turn 15°', () => { e.rotation_deg = ((e.rotation_deg || 0) + 15) % 360; touch() }, 'sm'),
      zonePick(e),
      e.kind === 'STALL' ? h('div', { class: 'stack' },
        pick('Stall class', p.stall_class || 'STANDARD', ['STANDARD', 'PREMIUM', 'RESERVED'].map((x) => [x, words(x)]), (v) => { p.stall_class = v; p.min_bid_paise = v === 'PREMIUM' ? p.min_bid_paise || 200000 : null }),
        p.stall_class === 'PREMIUM' && h('label', { class: 'field' }, 'Starting bid (₹)', h('input', { type: 'number', min: 1, value: (p.min_bid_paise || 0) / 100, onchange: (x) => { p.min_bid_paise = Math.round(Number(x.target.value) * 100); touch() } })),
        flag('Electricity', !!p.electricity, (v) => { p.electricity = v }), flag('Water', !!p.water, (v) => { p.water = v }),
        h('div', null, h('div', { class: 'small', style: 'font-weight:600' }, 'Allowed categories (none ticked = any)'), h('div', { class: 'row' }, CATEGORIES.map((c) => flag(words(c), (p.allowed_categories || []).includes(c), (v) => { p.allowed_categories = v ? [...(p.allowed_categories || []), c] : p.allowed_categories.filter((x) => x !== c) }))))) : '',
      e.kind === 'LOADING_BAY' ? h('div', { class: 'stack' }, flag('Bay is active', p.active !== false, (v) => { p.active = v }),
        h('div', { class: 'row' }, VEHICLES.map((t) => flag(words(t), (p.allowed_vehicle_types || []).includes(t), (v) => { p.allowed_vehicle_types = v ? [...(p.allowed_vehicle_types || []), t] : p.allowed_vehicle_types.filter((x) => x !== t) })))) : '',
      h('div', { class: 'row' },
        btn('Duplicate', () => { const copy = structuredClone(e); copy.id = crypto.randomUUID(); copy.code = nextCode(layout.elements, e.kind); copy.x_m = snap(Math.min(layout.width_m - e.width_m, e.x_m + e.width_m)); layout.elements.push(copy); selected = copy.id; touch() }, 'sm'),
        btn('Delete', remove, 'sm danger')),
      problems)
  }

  function zonePick(e) {
    const field = pick('Zone', e.zone_id, [['', 'No zone'], ...zones.items.map((z) => [z.id, z.name])], (v) => { e.zone_id = v || null })
    const add = newZone(ctx)
    addable(field.querySelector('select'), add.label, async () => {
      const made = await add.run()
      if (made) zones.items.push({ id: made[0], name: made[1] })
      return made
    })
    return field
  }

  function remove() { layout.elements = layout.elements.filter((x) => x.id !== selected); selected = null; touch() }
  function add(kind) {
    const [w, ht] = SIZE[kind]
    // First clear spot, so adding does not immediately create an overlap; the centre if the ground is full.
    const clear = (x, y) => layout.elements.every((o) => x + w <= o.x_m || x >= o.x_m + o.width_m || y + ht <= o.y_m || y >= o.y_m + o.height_m)
    let spot = [snap(layout.width_m / 2 - w / 2), snap(layout.height_m / 2 - ht / 2)]
    search: for (let y = 0; y + ht <= layout.height_m; y += 0.5) for (let x = 0; x + w <= layout.width_m; x += 0.5) if (clear(x, y)) { spot = [x, y]; break search }
    const e = { id: crypto.randomUUID(), kind, code: nextCode(layout.elements, kind), x_m: spot[0], y_m: spot[1], width_m: w, height_m: ht, rotation_deg: 0, zone_id: null, properties: {} }
    if (kind === 'STALL') e.properties = { stall_class: 'STANDARD', electricity: true, water: false, allowed_categories: [], min_bid_paise: null }
    if (kind === 'LOADING_BAY') e.properties = { allowed_vehicle_types: ['CAR', 'VAN'], active: true }
    layout.elements.push(e); selected = e.id; touch()
  }

  function drawStatus() {
    const saved = !editable ? '' : failed ? 'Not saved. Fix the problem shown, and it saves again.' : changed ? 'Saving…' : 'All changes saved.'
    status.textContent = `${published ? `Published version ${published.layout_version}. ` : 'Not published yet. '}${saved} Sizes are in metres; dragging snaps to half a metre.`
  }
  function draw() { drawCanvas(); drawSide(); drawStatus() }

  const body = () => ({ width_m: layout.width_m, height_m: layout.height_m, grid_increment_m: 0.5, elements: layout.elements.map((e) => ({ ...e, code: e.code || null })) })
  // One save at a time, so two can never race for the same revision.
  async function save() {
    clearTimeout(timer)
    while (saving) await saving
    if (!changed && revision) return !issues.length
    const sent = last
    saving = (async () => {
      try {
        const saved = await api('PUT', `${ctx.base}/venue/draft`, { ...body(), expected_draft_revision: revision })
        revision = saved.draft_revision; issues = saved.issues; failed = false
        changed = last !== sent
        if (mode === 'plan') drawCanvas()
        drawProblems()
        return saved.valid
      } catch (error) { failed = true; toast(explain(error), true); return false } finally { drawStatus() }
    })()
    try { return await saving } finally { saving = null }
  }
  async function publish(button) {
    const valid = await save()
    if (failed) return
    if (!valid) return toast('Fix the issues listed beside the plan before publishing.', true)
    const event = await api('GET', ctx.base)
    await run(() => api('POST', `${ctx.base}/venue/publish`, { expected_draft_revision: revision, expected_revision: event.planning_revision }), 'Venue published', button)
  }

  async function templates() {
    const list = await all('/venue-templates')
    const close = modal('Venue templates',
      h('p', { class: 'muted' }, 'Save a layout once and reuse it for your next event. Applying a template replaces this draft.'),
      table(['Name', 'Size', 'Elements', ''], list.map((t) => [t.name, `${t.width_m} × ${t.height_m} m`, t.element_count, h('div', { class: 'row' },
        editable && btn('Apply', async () => { if (!(await confirmed(`Replace this draft with “${t.name}”?`, 'Your current draft is replaced by the template.', 'Replace draft'))) return; close(); clearTimeout(timer); changed = false; await run(() => api('POST', `${ctx.base}/venue/apply-template`, { template_id: t.id, expected_draft_revision: revision }), 'Template applied') }, 'sm solid'),
        btn('Delete', async () => { if (!(await confirmed(`Delete template “${t.name}”?`, 'This cannot be undone.', 'Delete template', true))) return; await run(() => api('DELETE', `/venue-templates/${t.id}`), 'Template deleted'); close() }, 'sm danger'))]), 'No templates yet'),
      btn('Save this venue as a template', async () => { if (changed) await save(); close(); ask('Save as template', [['name', 'Template name', 'text', { required: true, full: true }]], 'Save', (v) => run(() => api('POST', '/venue-templates', { name: v.name, source_event_id: ctx.eid }), 'Template saved')) }))
  }

  const bays = ops.bays.length ? h('div', { class: 'stack' }, h('h2', null, 'Loading bay hours'), table(['Bay', 'Open from', 'Until', ''], ops.bays.map((b) => [b.code, when(b.availability_start_at), when(b.availability_end_at), btn('Change hours', () => {
    const f = fieldset([['availability_start_at', 'Open from', 'datetime-local', { value: toInput(b.availability_start_at) }], ['availability_end_at', 'Until', 'datetime-local', { value: toInput(b.availability_end_at) }]])
    const close = modal(`Hours for ${b.code}`, h('div', { class: 'fields' }, f.nodes), btn('Save', async (button) => { if (await run(() => api('PATCH', `${ctx.base}/loading-bays/${b.bay_id}`, { ...f.read(), expected_revision: ctx.event.planning_revision }), 'Bay hours saved', button)) close() }, 'solid'))
  }, 'sm')]))) : null

  const tab = (value, label) => h('button', { type: 'button', 'aria-pressed': String(mode === value), onclick: (e) => { mode = value; e.target.parentElement.querySelectorAll('button').forEach((b) => b.setAttribute('aria-pressed', String(b === e.target))); draw() } }, label)
  const root = h('div', { class: 'stack' },
    page('Venue', null, h('div', { class: 'seg' }, tab('plan', 'Plan'), tab('3d', '3D preview')), btn('Templates', templates),
      editable && btn('Undo', undo), editable && btn('Redo', redo), editable && btn('Publish', publish, 'solid')),
    status,
    !editable && h('div', { class: 'note blue' }, h('b', null, 'The layout is frozen. '), 'Stalls were allocated against it. Close bays under Disruptions.'),
    editable && h('div', { class: 'row' }, h('span', { class: 'small' }, 'Add:'), Object.keys(KINDS).map((k) => btn(words(k), () => add(k), 'sm'))),
    h('div', { class: 'two vb-layout' }, canvas, side),
    bays)
  const keys = (event) => {
    if (!root.isConnected) return removeEventListener('keydown', keys)
    const typing = /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) || document.querySelector('dialog[open]')
    if (!typing && mode === 'plan' && !event.metaKey && !event.ctrlKey) {
      if (event.key === '+' || event.key === '=') { zoomBy(1.25); return event.preventDefault() }
      if (event.key === '-' || event.key === '_') { zoomBy(1 / 1.25); return event.preventDefault() }
      if (event.key === '0') { fit(); drawCanvas(); return event.preventDefault() }
    }
    if (!editable || /INPUT|SELECT|TEXTAREA/.test(document.activeElement.tagName) || document.querySelector('dialog[open]')) return
    const key = event.key.toLowerCase()
    if ((event.metaKey || event.ctrlKey) && (key === 'z' || key === 'y')) {
      event.preventDefault()
      return key === 'y' || event.shiftKey ? redo() : undo()
    }
    const e = current()
    if (!e) return
    const step = { ArrowLeft: [-0.5, 0], ArrowRight: [0.5, 0], ArrowUp: [0, -0.5], ArrowDown: [0, 0.5] }[event.key]
    if (step) { e.x_m = Math.max(0, e.x_m + step[0]); e.y_m = Math.max(0, e.y_m + step[1]); touch(); event.preventDefault() }
    if (event.key === 'Delete' || event.key === 'Backspace') { remove(); event.preventDefault() }
  }
  addEventListener('keydown', keys)
  // Leaving the screen sends anything still waiting for the pause in typing.
  addEventListener('hashchange', () => { if (changed) save() }, { once: true })
  draw()
  return root
}
