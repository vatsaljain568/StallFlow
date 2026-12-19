// Drone view of a venue, drawn from the published layout on a 2D canvas. No people, no libraries.
import { h, words } from './ui.js'
import { planSvg, KINDS, centre } from './plan.js'

const AWNING = ['#3c5aa6', '#c8423b', '#e2a02f', '#2d6a4f', '#b5487a', '#5b7fb8']
const NEAR = 0.6
const shade = (hex, k) => `rgb(${[1, 3, 5].map((i) => Math.round(Math.min(255, parseInt(hex.slice(i, i + 2), 16) * k))).join(',')})`
const ease = (t) => t * t * (3 - 2 * t)

export function scene3d(layout, { zones = [], colour, focus, zone } = {}) {
  const W = layout.width_m, D = layout.height_m, span = Math.max(W, D * 1.3)
  const stalls = layout.elements.filter((e) => e.kind === 'STALL')
  const zoneIndex = Object.fromEntries(zones.map((z, i) => [z.id, i]))
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches
  const home = { x: W / 2, z: D / 2, y: 0, yaw: 0, pitch: 0.62, dist: span * 1.05 }
  let cam = { ...home }, flight = null, picked = null, spots = [], dirty = true, plain = false, seen = false

  // ── static geometry ──
  const faces = [] // {pts:[[x,y,z]], fill, stroke, layer}
  const add = (layer, pts, fill, stroke) => faces.push({ layer, pts, fill, stroke })
  const corners = (e, grow = 0) => {
    const [cx, cz] = centre(e), a = ((e.rotation_deg || 0) * Math.PI) / 180, w = e.width_m / 2 + grow, d = e.height_m / 2 + grow
    return [[-w, -d], [w, -d], [w, d], [-w, d]].map(([x, z]) => [cx + x * Math.cos(a) - z * Math.sin(a), cz + x * Math.sin(a) + z * Math.cos(a)])
  }
  const slab = (layer, e, y, fill, stroke, grow) => add(layer, corners(e, grow).map(([x, z]) => [x, y, z]), fill, stroke)
  const box = (base, y0, y1, fill) => {
    base.forEach(([x, z], i) => { const [x2, z2] = base[(i + 1) % base.length]; add(2, [[x, y0, z], [x2, y0, z2], [x2, y1, z2], [x, y1, z]], shade(fill, i % 2 ? 0.72 : 0.86)) })
    add(2, base.map(([x, z]) => [x, y1, z]), fill)
  }
  const roof = (base, y, peak, a, b) => {
    const cx = base.reduce((s, p) => s + p[0], 0) / 4, cz = base.reduce((s, p) => s + p[1], 0) / 4
    base.forEach(([x, z], i) => { const [x2, z2] = base[(i + 1) % 4]; add(2, [[x, y, z], [x2, y, z2], [cx, peak, cz]], i % 2 ? shade(a, i === 1 ? 0.8 : 1) : b, 'rgba(26,40,87,.35)') })
  }
  const post = (x, z, ht, fill, r = 0.12) => box([[x - r, z - r], [x + r, z - r], [x + r, z + r], [x - r, z + r]], 0, ht, fill)
  const tree = (x, z, r) => {
    post(x, z, r * 0.8, '#5a3e2b', 0.2)
    for (let t = 0; t < 2; t++) {
      const y = r * 0.7 + t * r * 0.8, rr = r * (1 - t * 0.3), ring = [0, 1, 2, 3, 4, 5].map((i) => [x + rr * Math.cos(i), z + rr * Math.sin(i)])
      ring.forEach(([px, pz], i) => { const [qx, qz] = ring[(i + 1) % 6]; add(2, [[px, y, pz], [qx, y, qz], [x, y + r * 1.5, z]], shade('#2f5a43', 0.7 + (i % 3) * 0.17)) })
    }
  }

  add(0, [[-span, 0, -span], [W + span, 0, -span], [W + span, 0, D + span], [-span, 0, D + span]], '#c9ab72')
  add(0, [[-4, 0, -4], [W + 4, 0, -4], [W + 4, 0, D + 4], [-4, 0, D + 4]], '#d9bd86')
  add(0, [[0, 0, 0], [W, 0, 0], [W, 0, D], [0, 0, D]], '#e6cf9c', 'rgba(90,60,20,.5)')
  for (const e of layout.elements) {
    if (e.kind === 'WALKWAY') slab(1, e, 0, '#efe0bd')
    else if (e.kind === 'LOADING_BAY') {
      slab(1, e, 0, '#7d91b5', '#23356b')
      for (let k = 1; k < 4; k++) slab(1, { ...e, y_m: e.y_m + (e.height_m * k) / 4 - 0.12, height_m: 0.24 }, 0, '#f2c14e')
    } else if (e.kind === 'FOOD_COURT') {
      slab(1, e, 0, '#c99462')
      for (let x = 1.6; x < e.width_m - 1; x += 3) for (let z = 1.6; z < e.height_m - 1; z += 3) { post(e.x_m + x, e.y_m + z, 1.1, '#8c5a3a'); roof(corners({ x_m: e.x_m + x - 0.9, y_m: e.y_m + z - 0.9, width_m: 1.8, height_m: 1.8 }), 1.9, 2.5, '#e8792b', '#f8eedb') }
    } else if (e.kind === 'VOLUNTEER_HQ') { box(corners(e), 0, 2.4, '#3c5aa6'); roof(corners(e, 0.3), 2.4, 3.8, '#1d2b5e', '#3c5aa6') }
    else if (e.kind === 'ENTRANCE' || e.kind === 'EXIT') {
      slab(1, e, 0, e.kind === 'ENTRANCE' ? '#e3a46b' : '#8fb09f')
      const z = e.y_m + e.height_m / 2, tint = e.kind === 'ENTRANCE' ? '#c8423b' : '#2d6a4f'
      post(e.x_m, z, 4.2, tint, 0.35); post(e.x_m + e.width_m, z, 4.2, tint, 0.35)
      box([[e.x_m, z - 0.25], [e.x_m + e.width_m, z - 0.25], [e.x_m + e.width_m, z + 0.25], [e.x_m, z + 0.25]], 3.5, 4.5, '#23356b')
    } else if (e.kind === 'OBSTACLE') tree(...centre(e), Math.min(e.width_m, e.height_m) / 2)
    else if (e.kind === 'WAITING_AREA') slab(1, e, 0, '#d9c29a', 'rgba(35,53,107,.5)')
  }
  stalls.forEach((e, i) => {
    const tint = colour?.(e)
    const main = tint || AWNING[e.zone_id in zoneIndex ? zoneIndex[e.zone_id] % AWNING.length : i % AWNING.length]
    slab(1, e, 0.02, 'rgba(70,45,15,.28)', null, 0.35)
    const base = corners(e, -0.25)
    box(corners(e, -0.55), 0, 1, '#8c5a3a')
    base.forEach(([x, z]) => post(x, z, 2.4, '#5a3e2b', 0.09))
    roof(corners(e, 0.1), 2.4, 3.5, main, tint ? shade(main, 1.15) : '#f8eedb')
  })
  for (let i = 0, seed = 21; i < 150; i++) {
    seed = (seed * 16807) % 2147483647
    const x = -span * 0.55 + ((seed % 1000) / 1000) * (W + span * 1.1)
    seed = (seed * 16807) % 2147483647
    const z = -span * 0.55 + ((seed % 1000) / 1000) * (D + span * 1.1)
    if (x > -6 && x < W + 6 && z > -6 && z < D + 6) continue
    tree(x, z, 1.2 + (seed % 100) / 90)
  }
  for (let x = 0; x <= W; x += 3) { post(x, 0, 1, '#5a3e2b', 0.08); post(x, D, 1, '#5a3e2b', 0.08) }
  for (let z = 3; z < D; z += 3) { post(0, z, 1, '#5a3e2b', 0.08); post(W, z, 1, '#5a3e2b', 0.08) }

  // ── camera ──
  const canvas = h('canvas', { tabindex: '0', role: 'img', 'aria-label': 'Drone view of the venue. Arrow keys turn, W A S D move, plus or minus zoom; the plain view shows the same layout flat.' })
  const info = h('div', { class: 'flat small', hidden: true })
  const counter = h('button', { type: 'button', class: 'btn sm', hidden: true }, 'Look out from the counter')
  const fly = (to, ms = 1400) => {
    let yaw = to.yaw ?? cam.yaw
    while (yaw - cam.yaw > Math.PI) yaw -= 2 * Math.PI
    while (cam.yaw - yaw > Math.PI) yaw += 2 * Math.PI
    if (still) { cam = { ...cam, ...to, yaw }; dirty = true; return }
    flight = { from: { ...cam }, to: { ...cam, ...to, yaw }, start: performance.now(), ms }
  }
  const nearest = (e, kind) => layout.elements.filter((x) => x.kind === kind).map((x) => [Math.hypot(centre(x)[0] - centre(e)[0], centre(x)[1] - centre(e)[1]), x]).sort((a, b) => a[0] - b[0])[0]
  // Which way a stall looks: towards the closest walkway.
  const facing = (e) => {
    const [cx, cz] = centre(e)
    const near = layout.elements.filter((x) => x.kind === 'WALKWAY').map((w) => [Math.max(w.x_m, Math.min(cx, w.x_m + w.width_m)) - cx, Math.max(w.y_m, Math.min(cz, w.y_m + w.height_m)) - cz]).sort((a, b) => Math.hypot(...a) - Math.hypot(...b))[0]
    const [dx, dz] = near || [0, 1], len = Math.hypot(dx, dz) || 1
    return [dx / len, dz / len]
  }
  const select = (e) => {
    picked = e; dirty = true
    const gate = nearest(e, 'ENTRANCE'), bay = nearest(e, 'LOADING_BAY')
    info.hidden = false; counter.hidden = false
    info.replaceChildren(h('b', null, `Stall ${e.code}`), ` · ${e.width_m} × ${e.height_m} m${e.properties?.electricity ? ' · power' : ''}${e.properties?.water ? ' · water' : ''}`,
      h('div', null, [gate && `${Math.round(gate[0])} m from the gate`, bay && `${Math.round(bay[0])} m to bay ${bay[1].code}`].filter(Boolean).join(' · '), ' (straight line)'))
    const [fx, fz] = facing(e)
    fly({ x: centre(e)[0], z: centre(e)[1], y: 1, pitch: 0.72, dist: 24, yaw: Math.atan2(-fx, fz) })
  }
  counter.addEventListener('click', () => {
    const [fx, fz] = facing(picked), [cx, cz] = centre(picked)
    // Stand just inside the awning and look out along the facing direction.
    fly({ x: cx + fx * 9, z: cz + fz * 9, y: 1.5, pitch: 0.03, dist: 9 - picked.height_m / 2 - 0.4, yaw: Math.atan2(fx, -fz) }, 1800)
  })
  const overview = () => { picked = null; info.hidden = counter.hidden = true; fly(home) }
  const toZone = (z) => {
    const list = stalls.filter((e) => e.zone_id === z.id)
    const x = list.reduce((s, e) => s + centre(e)[0], 0) / list.length, zz = list.reduce((s, e) => s + centre(e)[1], 0) / list.length
    fly({ x, z: zz, y: 0, pitch: 0.6, dist: Math.max(24, span * 0.45), yaw: cam.yaw + 0.5 })
  }
  // Opening drone shot: high and wide, then sweep down and round.
  const drone = () => {
    picked = null; info.hidden = counter.hidden = true
    if (still) return
    cam = { ...home, yaw: -1.1, pitch: 1.15, dist: span * 2.1 }
    fly(home, 5200)
  }

  // ── drawing ──
  function draw() {
    const w = canvas.clientWidth, ht = canvas.clientHeight
    if (!w || !ht) return
    const dpr = Math.min(2, devicePixelRatio || 1)
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(ht * dpr)) { canvas.width = Math.round(w * dpr); canvas.height = Math.round(ht * dpr) }
    const c = canvas.getContext('2d')
    c.setTransform(dpr, 0, 0, dpr, 0, 0)
    const sin = Math.sin(cam.yaw), cos = Math.cos(cam.yaw), sp = Math.sin(cam.pitch), cp = Math.cos(cam.pitch)
    const focal = Math.max(w, ht * 1.2) * 0.95
    const view = ([x, y, z]) => {
      const dx = x - cam.x, dy = y - cam.y, dz = z - cam.z
      const rx = dx * cos + dz * sin, rz = -dx * sin + dz * cos // rz grows towards the camera
      return [rx, dy * cp - rz * sp, cam.dist - rz * cp - dy * sp]
    }
    const project = ([x, y, d]) => [w / 2 + (focal * x) / d, ht / 2 - (focal * y) / d]
    const clip = (pts) => pts.flatMap((a, i) => {
      const b = pts[(i + 1) % pts.length], inA = a[2] > NEAR, inB = b[2] > NEAR
      const cut = () => { const t = (NEAR - a[2]) / (b[2] - a[2]); return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, NEAR] }
      return inA ? (inB ? [a] : [a, cut()]) : inB ? [cut()] : []
    })
    const horizon = Math.max(0, ht / 2 - focal * Math.tan(cam.pitch))
    const sky = c.createLinearGradient(0, 0, 0, horizon + 60)
    sky.addColorStop(0, '#f0b357'); sky.addColorStop(1, '#f4d9a6')
    c.fillStyle = sky; c.fillRect(0, 0, w, ht)
    c.fillStyle = '#c9ab72'; c.fillRect(0, horizon, w, ht - horizon)
    const list = []
    for (const f of faces) {
      const pts = clip(f.pts.map(view))
      if (pts.length < 3) continue
      list.push({ f, pts, depth: pts.reduce((s, p) => s + p[2], 0) / pts.length })
    }
    list.sort((a, b) => Math.min(a.f.layer, 2) - Math.min(b.f.layer, 2) || (a.f.layer === 2 ? b.depth - a.depth : 0))
    for (const { f, pts } of list) {
      c.beginPath()
      pts.map(project).forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)))
      c.closePath()
      c.fillStyle = f.fill; c.fill()
      if (f.stroke) { c.strokeStyle = f.stroke; c.lineWidth = 1; c.stroke() }
    }
    spots = []
    const tag = (at, text, sub, onPick, hot) => {
      const v = view(at)
      if (v[2] <= NEAR) return
      const [x, y] = project(v)
      if (x < 0 || x > w || y < 0 || y > ht) return // off screen: don't pile labels up at the edge
      c.font = '700 13px Figtree, sans-serif'
      const tw = Math.max(c.measureText(text).width, sub ? c.measureText(sub).width : 0) + 16, th = sub ? 36 : 22
      // Keep labels inside the picture instead of letting them run off a phone screen.
      const left = Math.max(4, Math.min(w - tw - 4, x - tw / 2)), top = Math.max(4, y - th)
      c.fillStyle = hot ? '#e8792b' : '#f8eedb'; c.fillRect(left, top, tw, th)
      c.strokeStyle = '#23356b'; c.lineWidth = 1.5; c.strokeRect(left, top, tw, th)
      c.fillStyle = '#23356b'; c.textAlign = 'center'; c.textBaseline = 'middle'; c.fillText(text, left + tw / 2, top + (sub ? 12 : 11))
      if (sub) { c.font = '600 11px Figtree, sans-serif'; c.fillText(sub, left + tw / 2, top + 26) }
      spots.push({ x: left, y: top, w: tw, h: th, onPick })
    }
    if (cam.dist > span * 0.6) {
      for (const z of zones) {
        const inZone = stalls.filter((e) => e.zone_id === z.id)
        if (inZone.length) tag([inZone.reduce((s, e) => s + centre(e)[0], 0) / inZone.length, 5, inZone.reduce((s, e) => s + centre(e)[1], 0) / inZone.length], z.name, `${inZone.length} stalls`, () => toZone(z), z.id === zone)
      }
    } else if (cam.pitch > 0.2) for (const e of stalls) tag([centre(e)[0], 3.7, centre(e)[1]], e.code, null, () => select(e), e === picked || e.id === focus)
    for (const e of stalls) { const v = view([centre(e)[0], 1.6, centre(e)[1]]); if (v[2] > NEAR) { const [x, y] = project(v), r = Math.max(10, (focal * 1.8) / v[2]); spots.push({ x: x - r, y: y - r, w: 2 * r, h: 2 * r, onPick: () => select(e), stall: true }) } }
    if (focus && cam.dist > span * 0.6) { const e = stalls.find((s) => s.id === focus); if (e) tag([centre(e)[0], 9, centre(e)[1]], `Your stall ${e.code}`, null, () => select(e), true) }
  }

  // ── input ──
  let drag = null
  const stop = () => { flight = null }
  // Slide over the ground in straight lines, in the direction the camera is facing.
  let moving = false // what a plain drag does: turn the view, or move across it
  const slide = (right, forward) => {
    stop()
    const sin = Math.sin(cam.yaw), cos = Math.cos(cam.yaw)
    cam.x = Math.max(-W * 0.25, Math.min(W * 1.25, cam.x + right * cos + forward * sin))
    cam.z = Math.max(-D * 0.25, Math.min(D * 1.25, cam.z + right * sin - forward * cos))
    dirty = true
  }
  const nudge = (right, forward) => slide(right * cam.dist * 0.08, forward * cam.dist * 0.08)
  canvas.addEventListener('contextmenu', (e) => e.preventDefault())
  canvas.addEventListener('pointerdown', (e) => { stop(); drag = { x: e.clientX, y: e.clientY, moved: 0, slide: moving || e.button === 2 || e.shiftKey }; canvas.setPointerCapture(e.pointerId) })
  canvas.addEventListener('pointermove', (e) => {
    if (!drag) return
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y
    if (drag.slide) { const k = (cam.dist * 1.1) / canvas.clientWidth; slide(-dx * k, dy * k) }
    else { cam.yaw += dx * 0.006; cam.pitch = Math.max(0.03, Math.min(1.45, cam.pitch + dy * 0.004)) }
    drag = { ...drag, x: e.clientX, y: e.clientY, moved: drag.moved + Math.abs(dx) + Math.abs(dy) }; dirty = true
  })
  canvas.addEventListener('pointerup', (e) => {
    const tap = drag && drag.moved < 6
    drag = null
    if (!tap) return
    const r = canvas.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top
    const hit = [...spots].reverse().filter((s) => x >= s.x && x <= s.x + s.w && y >= s.y && y <= s.y + s.h).sort((a, b) => !!a.stall - !!b.stall)[0]
    hit?.onPick()
  })
  const zoom = (k) => { stop(); cam.dist = Math.max(5, Math.min(span * 2.4, cam.dist * k)); dirty = true }
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.08 : 0.92) }, { passive: false })
  canvas.addEventListener('keydown', (e) => {
    const step = { ArrowLeft: () => { cam.yaw -= 0.1 }, ArrowRight: () => { cam.yaw += 0.1 }, ArrowUp: () => { cam.pitch = Math.min(1.45, cam.pitch + 0.08) }, ArrowDown: () => { cam.pitch = Math.max(0.03, cam.pitch - 0.08) } }[e.key]
    if (step) { stop(); step(); dirty = true; e.preventDefault() }
    const move = { w: [0, 1], s: [0, -1], a: [-1, 0], d: [1, 0] }[e.key.toLowerCase()]
    if (move) { nudge(...move); e.preventDefault() }
    if (e.key === '+' || e.key === '=') zoom(0.9)
    if (e.key === '-') zoom(1.1)
  })

  const stage = h('div', null, canvas)
  const toggle = h('button', { type: 'button', class: 'btn sm' }, 'Plain view')
  toggle.addEventListener('click', () => {
    plain = !plain; toggle.textContent = plain ? '3D view' : 'Plain view'; dirty = true
    root.querySelector('.moves').hidden = plain
    stage.replaceChildren(plain ? planSvg(layout, { fill: (e) => (e.kind === 'STALL' ? colour?.(e) || (e.id === focus ? '#e8792b' : KINDS.STALL) : null) }) : canvas)
  })
  const button = (label, fn) => h('button', { type: 'button', class: 'btn sm', onclick: fn }, label)
  const stallList = h('select', { 'aria-label': 'Fly to a stall', 'data-filter': true, style: 'width:auto', onchange: (e) => { const s = stalls.find((x) => x.id === e.target.value); if (s) select(s) } }, h('option', { value: '' }, 'Fly to a stall…'), [...stalls].sort((a, b) => String(a.code).localeCompare(String(b.code))).map((e) => h('option', { value: e.id }, e.code)))
  const mode = button('Drag: turn', () => { moving = !moving; mode.textContent = moving ? 'Drag: move' : 'Drag: turn' })
  const arrows = [['←', 'Move left', -1, 0], ['↑', 'Move forward', 0, 1], ['↓', 'Move back', 0, -1], ['→', 'Move right', 1, 0]]
    .map(([text, label, x, z]) => h('button', { type: 'button', class: 'btn sm', 'aria-label': label, title: label, onclick: () => nudge(x, z) }, text))
  const root = h('div', { class: 'sky' }, stage, h('div', { class: 'over' }, button('Whole ground', overview), button('Replay drone shot', drone), stallList, toggle),
    h('div', { class: 'moves', role: 'group', 'aria-label': 'Move the view' }, mode, arrows), h('div', { class: 'caption' }, info, counter))

  function loop(now) {
    if (!canvas.isConnected) { if (seen && !root.isConnected) return } else seen = true
    if (flight) {
      const t = Math.min(1, (now - flight.start) / flight.ms), k = ease(t)
      for (const key of Object.keys(flight.to)) cam[key] = flight.from[key] + (flight.to[key] - flight.from[key]) * k
      if (t === 1) flight = null
      dirty = true
    }
    if (dirty && !plain && canvas.clientWidth) { draw(); dirty = false }
    requestAnimationFrame(loop)
  }
  addEventListener('resize', () => { dirty = true })
  requestAnimationFrame(loop)
  drone()
  if (focus) setTimeout(() => { const e = stalls.find((s) => s.id === focus); if (e && !drag) select(e) }, still ? 0 : 5400)
  return root
}
