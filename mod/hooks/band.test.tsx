import { expect, test } from 'claude-code/testing'

import { picture, svg } from './picture'
import { paceOf, waitsForPerson } from './register'

const NOW = Date.UTC(2027, 2, 3, 12)
const BAND = { plugin: 'brainery-band', component: 'AbovePrompt', surface: 'desktop', props: { hasSurvey: false } } as const
const DAY = 86_400_000

const engine = (on: any, store: Record<string, unknown> = {}, rateLimits: unknown[] = []) => {
  const clock = { now: NOW }
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('session.id', () => ({ value: 'one' }))
  on('session.usage', () => ({ value: { startedAt: 0, context: { window: 1_000_000, tokens: 98_000 }, rateLimits, cost: { usd: 0 } } }))
  on('clock.every', () => ({ value: undefined }))
  on('clock.now', () => ({ value: clock.now }))
  on('store.get', (_: unknown, e: { key: string }) => ({ value: store[e.key] }))
  on('store.set', (_: unknown, e: { key: string; value: unknown }) => {
    store[e.key] = e.value
    return { value: undefined }
  })
  on('clock.after', (_: unknown, e: { fn?: () => void }) => {
    e.fn?.()
    return { value: undefined }
  })
  on('fs.list', () => ({ value: [] }))
  on('agent.list', () => ({ value: [] }))
  on('turn.start', (_: unknown, e: { turnId: string }) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  return clock
}
const start = ($: any) => $.session.start({ cwd: '/', surface: 'desktop', isInteractive: true })
const finish = ($: any, answer: string, reason = 'answer') => $.turn.complete({ turnId: 't', answer, reason, durationMs: 1, isAborted: reason === 'aborted' })
const alt = async (ui: any) => ((await ui.find({ type: 'Svg' })) as { props?: { alt?: string } } | undefined)?.props?.alt

test('cache, whole context and the pace of the week, and nothing else', async ($, on) => {
  const clock = engine(on, { 'chat:one': { cacheAt: NOW - 18 * 60_000, removed: 1_102_000, compacts: 3, asks: false } },
    [{ kind: 'seven_day', percentUsed: 60, resetsAt: new Date(NOW + 3.5 * DAY).toISOString() }, { kind: 'five_hour', percentUsed: 77 }])
  await start($)
  const ui = await $.ui.mount(BAND as never)
  for (const text of [/^42m$/, /^1\.2M$/, /3×/, /^60%$/, /^ \+10$/]) expect(await ui.find({ type: 'Text', text })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: /77/ })).toBeUndefined()
  clock.now += 60 * 60_000
  await ui.unmount()
  const later = await $.ui.mount(BAND as never)
  expect(await later.find({ type: 'Text', text: /^cold$/ })).toBeDefined()
  await later.unmount()
})

test('a finished answer with a question keeps the question mark, also after a restart, until the person writes', async ($, on) => {
  const store: Record<string, unknown> = {}
  engine(on, store)
  await start($)
  await finish($, 'Done.\n\nShall I send it?')
  let ui = await $.ui.mount(BAND as never)
  expect(await alt(ui)).toBe('Waiting for your answer')
  await ui.unmount()
  expect((store['chat:one'] as { asks: boolean }).asks).toBe(true)
  await $.turn.start({ turnId: 't2' } as never)
  ui = await $.ui.mount(BAND as never)
  expect(await alt(ui)).toBe('Working')
  await ui.unmount()
  await finish($, 'All sent. Nothing is left.')
  ui = await $.ui.mount(BAND as never)
  expect(await alt(ui)).toBe('Nothing open')
  await ui.unmount()
  await finish($, '', 'error')
  ui = await $.ui.mount(BAND as never)
  expect(await alt(ui)).toBe('Waiting for your answer')
  await ui.unmount()
})

test('which endings wait for the person', () => {
  for (const s of ['Shall I?', '**Hangisi olsun?**', 'Which one? Take your time.\nA or B?', 'Beğenirsen "bitti" yaz, repo\'yu açayım.', '"Listeyi çıkar" dersen başlarım.', 'Let me know which one.', '🟨 The file is still open.'])
    expect(waitsForPerson(s)).toBe(true)
  for (const s of ['Done.', 'Hepsi kaydedildi.', 'Neden mi?\n🏁 BİTTİ', 'Code:\n```\na ? b : c\nwhy?\n```\nFixed.', '']) expect(waitsForPerson(s)).toBe(false)
})

test('the pace compares use with the part of the week that has passed', () => {
  const reset = (days: number) => new Date(NOW + days * DAY).toISOString()
  expect(paceOf(50, reset(3.5), NOW)).toBe(0)
  expect(paceOf(98, reset(2.1), NOW)).toBe(28)
  expect(paceOf(10, reset(1.4), NOW)).toBe(-70)
})

test('the question mark is drawn only while it waits, and the eye closes only in sleep', () => {
  const has = (isWorking: boolean, asks: boolean, color: string) => picture({ isWorking, asks }, 0).flat().includes(color)
  expect(has(false, true, '#FACC15')).toBe(true)
  expect(has(true, false, '#FACC15')).toBe(false)
  const eye = (isWorking: boolean) => picture({ isWorking, asks: false }, 3).flat().filter(c => c === '#1F1F1F').length
  expect(eye(true) > eye(false)).toBe(true)
  expect(svg({ isWorking: true, asks: false }).startsWith('<svg')).toBe(true)
})

test('with room beside the message box the row above stays away', async ($, on) => {
  engine(on, { 'chat:one': { cacheAt: NOW, removed: 0, compacts: 0, asks: true } })
  await start($)
  const props = { maxColumns: 60, floatRows: 20, floatColumns: 100, isWorking: false, view: { kind: 'main' } }
  for (const surface of ['desktop', 'terminal']) {
    const beside = await $.ui.mount({ plugin: 'brainery-band', component: 'BesidePrompt', surface, props } as never)
    expect(await beside.find({ type: 'Text', text: /60m/, in: 'beside' } as never)).toBeDefined()
    await beside.unmount()
  }
  const narrow = await $.ui.mount({ plugin: 'brainery-band', component: 'BesidePrompt', surface: 'desktop', props: { ...props, maxColumns: 10 } } as never)
  expect(await narrow.find({ type: 'Client' } as never)).toBeUndefined()
  await narrow.unmount()
})
