// Command palette: Ctrl or ⌘ + K jumps to any section or event.
import { h, icon } from './ui.js'
import { all } from './api.js'

let open = null
export function palette({ sections = [], event = null } = {}) {
  if (open) return
  const input = h('input', { type: 'search', placeholder: 'Jump to a section or event…', 'aria-label': 'Search', autocomplete: 'off', spellcheck: 'false' })
  const list = h('ul', { class: 'pal-list', role: 'listbox' })
  const d = h('dialog', { class: 'palette', 'aria-label': 'Command palette' },
    h('div', { class: 'pal-search' }, icon('search'), input, h('kbd', null, 'Esc')), list,
    h('div', { class: 'pal-foot' }, h('span', null, h('kbd', null, '↑'), h('kbd', null, '↓'), ' to move'), h('span', null, h('kbd', null, 'Enter'), ' to open')))
  let items = [
    ...sections.map(([label, href, ic]) => ({ label, href, ic, group: event ? event.name : 'Sections' })),
    { label: 'All events', href: '#/o', ic: 'back', group: 'Go to' }, { label: 'Account', href: '#/o/account', ic: 'account', group: 'Go to' },
  ]
  let pick = 0
  const draw = () => {
    const q = input.value.trim().toLowerCase()
    const shown = items.filter((i) => !q || i.label.toLowerCase().includes(q) || i.group.toLowerCase().includes(q))
    pick = Math.min(pick, Math.max(0, shown.length - 1))
    let group = null
    list.replaceChildren(...shown.flatMap((it, n) => [
      it.group !== group && (group = it.group, h('li', { class: 'pal-group', role: 'presentation' }, it.group)),
      h('li', { role: 'option', 'aria-selected': String(n === pick), class: 'pal-item', onclick: () => go(it), onmousemove: () => { if (pick !== n) { pick = n; draw() } } }, icon(it.ic), h('span', null, it.label), h('span', { class: 'pal-hint' }, 'Open')),
    ].filter(Boolean)))
    if (!shown.length) list.append(h('li', { class: 'pal-empty' }, 'Nothing matches'))
    list.querySelector('[aria-selected=true]')?.scrollIntoView({ block: 'nearest' })
    return shown
  }
  const go = (it) => { d.close(); location.hash = it.href }
  input.addEventListener('input', () => { pick = 0; draw() })
  input.addEventListener('keydown', (e) => {
    const shown = draw()
    if (e.key === 'ArrowDown') { e.preventDefault(); pick = (pick + 1) % shown.length; draw() }
    if (e.key === 'ArrowUp') { e.preventDefault(); pick = (pick - 1 + shown.length) % shown.length; draw() }
    if (e.key === 'Enter' && shown[pick]) go(shown[pick])
  })
  d.addEventListener('close', () => { d.remove(); open = null })
  d.addEventListener('mousedown', (e) => { if (e.target === d) d.close() })
  document.body.append(d)
  open = d
  d.showModal()
  draw()
  all('/events').then((events) => {
    items = [...items, ...events.map((e) => ({ label: e.name, href: `#/o/e/${e.id}/overview`, ic: 'flag', group: 'Events' }))]
    if (open === d) draw()
  }).catch(() => {})
}
