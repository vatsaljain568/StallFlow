// Bay-by-time chart of a plan.
import { h, time } from './ui.js'

export function timeline(assignments, { bays, vendorName, stallOf, ops, opening }) {
  const slots = assignments.filter((a) => a.unload_start_at)
  if (!slots.length) return h('div', { class: 'empty' }, 'No timed slots yet')
  const t = (iso) => new Date(iso).getTime()
  const from = Math.min(...slots.map((a) => t(a.unload_start_at)))
  const to = Math.max(...slots.map((a) => t(a.estimated_ready_at || a.unload_end_at)), opening ? t(opening) : 0)
  const width = 1000, left = 56, row = 40
  const x = (iso) => left + ((t(iso) - from) / Math.max(1, to - from)) * (width - left - 16)
  const height = bays.length * row + 46
  const svg = h('svg:svg', { viewBox: `0 0 ${width} ${height}`, role: 'img', 'aria-label': 'Unloading timeline. The table below has the same information.' })
  const text = (tx, ty, value, extra = {}) => h('svg:text', { x: tx, y: ty, 'font-size': 12, fill: '#565f7e', ...extra }, value)
  for (let i = 0; i <= 6; i++) {
    const at = new Date(from + ((to - from) * i) / 6).toISOString()
    svg.append(h('svg:line', { x1: x(at), y1: 22, x2: x(at), y2: height - 8, stroke: '#dce0eb', 'stroke-dasharray': '3 4' }), text(x(at), 14, time(at), { 'text-anchor': i === 0 ? 'start' : i === 6 ? 'end' : 'middle' }))
  }
  bays.forEach((bay, i) => {
    const y = 26 + i * row
    svg.append(text(8, y + 20, bay.code, { 'font-weight': 700, 'font-size': 14, fill: '#121a3b' }))
    for (const a of slots.filter((s) => s.bay_id === bay.bay_id)) {
      const state = ops?.[a.vendor_id]
      const fill = a.validity === 'STALE' ? '#cf3f5a' : ['SETTING_UP', 'READY'].includes(state) ? '#1d936a' : state === 'UNLOADING' ? '#3a6fd6' : a.classification === 'LATE' ? '#ee6c4d' : '#f4a91f'
      const w = Math.max(4, x(a.unload_end_at) - x(a.unload_start_at))
      const name = vendorName[a.vendor_id] || ''
      const stall = stallOf?.[a.vendor_id] || ''
      svg.append(h('svg:g', null,
        h('svg:title', null, `${stall} ${name}: ${time(a.unload_start_at)} to ${time(a.unload_end_at)}`),
        h('svg:rect', { x: x(a.unload_start_at), y: y + 4, width: w, height: 24, rx: 5, fill, class: 'slot' }),
        // Only the stall code goes on the block; the vendor's name is in the tooltip and table.
        w >= 22 ? text(x(a.unload_start_at) + w / 2, y + 20, stall, { 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 700, fill: fill === '#f4a91f' ? '#0f1736' : '#fff' }) : null))
    }
  })
  if (opening) svg.append(h('svg:line', { x1: x(opening), y1: 22, x2: x(opening), y2: height - 8, stroke: '#ee6c4d', 'stroke-width': 2 }), text(x(opening), height - 1, 'Opening', { 'text-anchor': 'end', fill: '#ee6c4d', 'font-weight': 700 }))
  const now = new Date().toISOString()
  if (t(now) > from && t(now) < to) svg.append(h('svg:line', { x1: x(now), y1: 22, x2: x(now), y2: height - 8, stroke: '#18234d', 'stroke-width': 2, 'stroke-dasharray': '6 4', class: 'now' }))
  return h('div', { class: 'plan' }, svg)
}
