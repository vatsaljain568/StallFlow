// Small, shared motion helpers. All of them stand still when the person prefers reduced motion.
import { h } from './ui.js'

const still = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

// A string of festival lights hanging across a night band.
const COLOURS = ['#f4a91f', '#ee6c4d', '#ffd36b', '#7fb2ff', '#f4a91f', '#ff9a7a']
export function lights(count = 22) {
  const wrap = h('div', { class: 'lights', 'aria-hidden': 'true' })
  const svg = h('svg:svg', { viewBox: '0 0 100 40', preserveAspectRatio: 'none' })
  svg.append(h('svg:path', { d: 'M-2 4 Q25 26 50 8 T102 6', fill: 'none', stroke: 'rgba(255,255,255,.22)', 'stroke-width': '.25', 'vector-effect': 'non-scaling-stroke' }))
  wrap.append(svg)
  for (let i = 0; i < count; i++) {
    const x = (i + 0.5) * (100 / count)
    // Follow the drooping wire: two shallow arcs.
    const y = x < 50 ? 4 + Math.sin((x / 50) * Math.PI) * 14 : 8 + Math.sin(((x - 50) / 52) * Math.PI) * 10
    wrap.append(h('i', { style: `--x:${x.toFixed(1)};--y:${(y * 0.8).toFixed(1)};--c:${COLOURS[i % COLOURS.length]};--d:${((i * 0.37) % 3).toFixed(2)}` }))
  }
  return wrap
}

// Numbers in stat tiles count up from zero the first time they are shown.
function countUp(el) {
  const text = el.textContent.trim()
  const m = text.match(/^(\d+)(.*)$/)
  if (!m || still()) return
  const target = Number(m[1]), rest = m[2]
  if (target === 0) return
  const start = performance.now(), dur = Math.min(1200, 500 + target * 25)
  const step = (now) => {
    const t = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - t, 3)
    el.textContent = Math.round(target * e) + rest
    if (t < 1) requestAnimationFrame(step)
  }
  requestAnimationFrame(step)
}

// Blocks fade and rise in, one after another. Anything below the fold waits until it is scrolled to.
export function enter(root) {
  if (still()) return
  const main = root.querySelector('main')
  if (!main) return
  const blocks = [...main.querySelectorAll(':scope > .stack > *, :scope > .stack > .two > .stack > *, :scope > .stack > .dash > .stack > *, .phone > *')]
    .filter((el) => !el.classList.contains('lights'))
  const seen = new IntersectionObserver((entries) => entries.forEach((e) => {
    if (!e.isIntersecting) return
    seen.unobserve(e.target)
    e.target.classList.add('in')
    e.target.querySelectorAll('.stat b').forEach(countUp)
  }), { rootMargin: '0px 0px -6% 0px' })
  rings()
  blocks.forEach((el, i) => { el.classList.add('reveal'); el.style.setProperty('--i', Math.min(i, 8)); seen.observe(el) })
  // Never leave anything hidden: whatever is on screen after a moment is shown regardless.
  setTimeout(() => blocks.forEach((el) => { const r = el.getBoundingClientRect(); if (r.top < innerHeight && !el.classList.contains('in')) { el.classList.add('in'); el.querySelectorAll('.stat b').forEach(countUp) } }), 900)
}

// Tiny visitors walk the lanes of the ground plan drawn behind every page.
// The plan is a 1600 × 1000 drawing shown 1500 px wide, centred, 120 px from the top, fixed.
export function crowd() {
  if (still() || document.querySelector('canvas.crowd')) return
  const cv = h('canvas', { class: 'crowd', 'aria-hidden': 'true' })
  document.body.prepend(cv)
  const c = cv.getContext('2d')
  const S = 1500 / 1600
  // Paths in plan units: the two lanes, and a loop just inside the fence.
  const paths = [[[120, 470], [1480, 470]], [[780, 110], [780, 890]], [[150, 140], [1450, 140], [1450, 860], [150, 860], [150, 140]]]
  const len = (p) => p.slice(1).reduce((s, q, i) => s + Math.hypot(q[0] - p[i][0], q[1] - p[i][1]), 0)
  const at = (p, d) => {
    for (let i = 1; i < p.length; i++) {
      const seg = Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1])
      if (d <= seg) { const t = d / seg; return [p[i - 1][0] + (p[i][0] - p[i - 1][0]) * t, p[i - 1][1] + (p[i][1] - p[i - 1][1]) * t] }
      d -= seg
    }
    return p.at(-1)
  }
  const tones = ['18,26,59', '18,26,59', '18,26,59', '238,108,77', '58,111,214', '244,169,31']
  const people = Array.from({ length: 56 }, (_, i) => {
    const path = paths[i % 3 === 2 ? 2 : i % 2]
    return { path, total: len(path), d: Math.random() * len(path), v: (8 + Math.random() * 16) * (Math.random() < 0.5 ? -1 : 1), off: (Math.random() - 0.5) * 34, tone: tones[i % tones.length], r: 2 + Math.random() * 1.4 }
  })
  let last = performance.now()
  const frame = (now) => {
    requestAnimationFrame(frame)
    const dt = Math.min(0.05, (now - last) / 1000); last = now
    if (document.hidden) return
    const dpr = Math.min(2, devicePixelRatio || 1), W = innerWidth, H = innerHeight
    if (cv.width !== Math.round(W * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr) }
    c.setTransform(dpr, 0, 0, dpr, 0, 0); c.clearRect(0, 0, W, H)
    const ox = (W - 1500) / 2, oy = 120
    for (const p of people) {
      p.d = (p.d + p.v * dt + p.total) % p.total
      const [x, y] = at(p.path, p.d)
      const horiz = p.path === paths[0]
      const px = ox + (x + (horiz ? 0 : p.off)) * S, py = oy + (y + (horiz ? p.off : 0)) * S
      if (px < -10 || py < -10 || px > W + 10 || py > H + 10) continue
      c.fillStyle = `rgba(${p.tone},.32)`
      c.beginPath(); c.arc(px, py, p.r, 0, 7); c.fill()
    }
  }
  requestAnimationFrame(frame)
}

// A soft lantern glow follows the pointer across cards.
export function spotlight() {
  document.addEventListener('pointermove', (e) => {
    const el = e.target.closest?.('.card, .stat, .flat, .ticket')
    if (!el) return
    const r = el.getBoundingClientRect()
    el.style.setProperty('--mx', `${e.clientX - r.left}px`)
    el.style.setProperty('--my', `${e.clientY - r.top}px`)
  }, { passive: true })
}

// Keeps progress rings honest between refreshes: elapsed time over expected time.
function tickRings() {
  for (const r of document.querySelectorAll('svg.ring[data-start]')) {
    const s = new Date(r.dataset.start), e = new Date(r.dataset.end), now = Date.now()
    const t = Math.max(0, Math.min(1, (now - s) / Math.max(1, e - s)))
    r.querySelector('.ring-bar').style.strokeDashoffset = String(113.1 * (1 - t))
    const left = Math.round((e - now) / 60000)
    r.querySelector('.ring-text').textContent = left > 0 ? `${left}m` : 'due'
    r.classList.toggle('over', left <= 0)
  }
}
setInterval(tickRings, 5000)
export const rings = () => requestAnimationFrame(tickRings)
