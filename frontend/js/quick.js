// Creating a zone or a volunteer from inside a list that needs one.
import { api } from './api.js'
import { quick, toInput } from './ui.js'

export const newZone = (ctx) => ({
  label: 'Add a new zone',
  run: () => quick('New zone', [['name', 'Zone name', 'text', { required: true, full: true }]], async (v) => {
    const zone = await api('POST', `${ctx.base}/zones`, v)
    return [zone.id, zone.name]
  }),
})

export const newVolunteer = (ctx) => ({
  label: 'Add a new volunteer',
  run: () => quick('New volunteer', [
    ['name', 'Name', 'text', { required: true }],
    ['contact_phone', 'Phone (optional)', 'text'],
    ['shift_start_at', 'Shift starts', 'datetime-local', { value: toInput(ctx.event.setup_start_at), required: true }],
    ['shift_end_at', 'Shift ends', 'datetime-local', { value: toInput(ctx.event.end_at), required: true }],
  ], async (v) => {
    const person = await api('POST', `${ctx.base}/volunteers`, v)
    return [person.id, person.name]
  }),
})
