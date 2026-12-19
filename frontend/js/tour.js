// Drone tour. A signed-in organiser flies over their own published venue; visitors get a labelled sample,
// because no event data is public.
import { h, brand } from './ui.js'
import { api, all, auth } from './api.js'
import { scene3d } from './venue3d.js'

const rect = (kind, code, x, y, w, ht, zone, props = {}) => ({ id: code, kind, code, x_m: x, y_m: y, width_m: w, height_m: ht, rotation_deg: 0, zone_id: zone, properties: props })

export function sample() {
  const els = [1, 2, 3].map((i) => rect('LOADING_BAY', `B0${i}`, 2 + (i - 1) * 7, 0, 6, 5, null))
  els.push(rect('WALKWAY', 'LANE', 2, 6, 60, 3, null), rect('WALKWAY', 'CROSS', 2, 21, 60, 4, null), rect('WALKWAY', 'SPINE', 29, 9, 6, 31, null),
    rect('ENTRANCE', 'MAIN', 29, 40, 6, 4, null), rect('FOOD_COURT', 'FOOD', 41, 30, 12, 11, null), rect('VOLUNTEER_HQ', 'HQ', 3, 36, 6, 5, null), rect('OBSTACLE', 'TREE', 14, 32, 5, 5, null))
  const stall = (n, x, y, zone) => els.push(rect('STALL', `S${String(n).padStart(2, '0')}`, x, y, 3.5, 3.5, zone, { electricity: true, water: zone === 'spice' }))
  for (let i = 0; i < 6; i++) { stall(i + 1, i < 3 ? 24 : 36, 9.5 + (i % 3) * 3.8, 'spice'); stall(i + 7, 2 + i * 4, 17, 'craft'); stall(i + 13, 2 + i * 4, 26, 'craft'); stall(i + 19, 38 + i * 4, 17, 'wool') }
  for (let i = 0; i < 4; i++) stall(i + 25, i < 2 ? 24 : 36, 26 + (i % 2) * 5, 'court')
  return { width_m: 64, height_m: 44, elements: els }
}

async function own() {
  if (!auth.token) return null
  try {
    // A running event is more useful to look at than a closed one.
    const events = (await all('/events')).sort((a, b) => (a.stage === 'CLOSED') - (b.stage === 'CLOSED'))
    for (const event of events) {
      const [venue, zones] = await Promise.all([api('GET', `/events/${event.id}/venue`).catch(() => null), api('GET', `/events/${event.id}/zones`).catch(() => ({ items: [] }))])
      if (venue) return { venue, zones: zones.items, name: event.name }
    }
  } catch { /* an expired sign-in just shows the sample */ }
  return null
}

export async function tour() {
  const zones = [{ id: 'craft', name: 'Craft bazaar' }, { id: 'spice', name: 'Spice lane' }, { id: 'wool', name: 'Woollens row' }, { id: 'court', name: 'Lantern court' }]
  const mine = await own()
  return h('div', null,
    h('header', { class: 'top' }, brand('index.html'), h('a', { class: 'btn', style: 'color:var(--card);border-color:var(--card)', href: mine ? '#/o' : '#/signin' }, mine ? 'Your events' : 'Organiser sign in')),
    h('main', { class: 'main stack', style: 'margin:0 auto' }, h('div', null, h('h1', null, 'Fly over the ground'),
      h('p', { class: 'muted' }, `${mine ? `${mine.name}, your published venue.` : 'A sample layout. Your vendors get this view of your own published venue.'} Pick a zone or a stall, drag to turn, Shift-drag or the arrows to move, scroll to zoom.`)),
      scene3d(mine?.venue || sample(), { zones: mine?.zones || zones })))
}
