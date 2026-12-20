// Top-down venue drawing in metres. Used by the builder, allocation, ground view and tests of fit.
import { h, words } from './ui.js'

export const KINDS = {
  STALL: '#ffd27a', LOADING_BAY: '#8fb0ee', ENTRANCE: '#f59a7d', EXIT: '#7fcfae', WAITING_AREA: '#e4e7f2',
  FOOD_COURT: '#f6b0bd', VOLUNTEER_HQ: '#b7c4ee', WALKWAY: '#f4f5fa', OBSTACLE: '#c9cdd9',
}

export const centre = (e) => [e.x_m + e.width_m / 2, e.y_m + e.height_m / 2]
export const distance = (a, b) => Math.hypot(centre(a)[0] - centre(b)[0], centre(a)[1] - centre(b)[1])

export function planSvg(layout, { fill, onPick, selected, label } = {}) {
  const svg = h('svg:svg', { class: 'venue', viewBox: `0 0 ${layout.width_m} ${layout.height_m}`, role: 'img', 'aria-label': 'Venue plan' })
  for (let x = 0; x <= layout.width_m; x += 4) svg.append(h('svg:line', { x1: x, y1: 0, x2: x, y2: layout.height_m, stroke: '#18234d', 'stroke-opacity': 0.07, 'stroke-width': 0.06 }))
  for (let y = 0; y <= layout.height_m; y += 4) svg.append(h('svg:line', { x1: 0, y1: y, x2: layout.width_m, y2: y, stroke: '#18234d', 'stroke-opacity': 0.07, 'stroke-width': 0.06 }))
  // Walkways first so everything else sits on top of them.
  const order = [...layout.elements].sort((a, b) => (b.kind === 'WALKWAY') - (a.kind === 'WALKWAY'))
  for (const e of order) {
    const [cx, cy] = centre(e)
    const picked = selected && e.id === selected
    const g = h('svg:g', { transform: `rotate(${e.rotation_deg || 0} ${cx} ${cy})`, 'data-id': e.id, style: onPick ? 'cursor:pointer' : null },
      h('svg:rect', { x: e.x_m, y: e.y_m, width: e.width_m, height: e.height_m, rx: e.kind === 'WALKWAY' ? 0 : 0.25, fill: fill?.(e) || KINDS[e.kind], stroke: picked ? '#ee6c4d' : '#18234d', 'stroke-opacity': picked ? 1 : 0.45, 'stroke-width': picked ? 0.45 : 0.08, class: 'el' }),
      h('svg:title', null, `${e.code || words(e.kind)} · ${e.width_m} × ${e.height_m} m`))
    const text = label ? label(e) : e.kind === 'STALL' || e.kind === 'LOADING_BAY' ? e.code : words(e.kind)
    if (text) g.append(h('svg:text', { x: cx, y: cy, 'text-anchor': 'middle', 'dominant-baseline': 'central', 'font-size': Math.min(1.5, (e.width_m / Math.max(3, text.length)) * 1.5), 'font-weight': 700, fill: '#121a3b', 'pointer-events': 'none' }, text))
    if (onPick) g.addEventListener('click', () => onPick(e))
    svg.append(g)
  }
  return svg
}
