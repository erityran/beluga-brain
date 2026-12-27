import { expect, test } from 'claude-code/testing'

import { body, TRICK, trickAt } from './mascot'
import { strips, svg } from './picture'
import { paceOf, waitsForPerson } from './register'

const NOW = Date.UTC(2027, 2, 3, 12)
const BAND = { plugin: 'beluga', component: 'AbovePrompt', surface: 'desktop', props: { hasSurvey: false } } as const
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
  for (const s of ['Shall I?', '**Hangisi olsun?**', 'Which one? Take your time.\nA or B?', 'Beğenirsen "bitti" yaz, repo\'yu açayım.', '"Listeyi çıkar" dersen başlarım.', 'Let me know which one.', '🟨 The file is still open.', 'Which file?\n- a.md\n- b.md', 'Sileyim mi?\n\nKaynaklar: a.md', 'Onay ver, başlayayım.'])
    expect(waitsForPerson(s)).toBe(true)
  for (const s of ['Done.', 'Hepsi kaydedildi.', 'Neden bozuldu?\nTarih yanlıştı. Düzelttim.', '## What changed?\n\nTwo files.', 'Neden mi?\n🏁 BİTTİ', 'Code:\n```\na ? b : c\nwhy?\n```\nFixed.', '']) expect(waitsForPerson(s)).toBe(false)
})

test('the pace compares use with the part of the week that has passed', () => {
  const reset = (days: number) => new Date(NOW + days * DAY).toISOString()
  expect(paceOf(50, reset(3.5), NOW)).toBe(0)
  expect(paceOf(98, reset(2.1), NOW)).toBe(28)
  expect(paceOf(10, reset(1.4), NOW)).toBe(-70)
})

test('the question mark is drawn only while it waits, and every movement ends where it began', () => {
  const moods = [{ isWorking: true, asks: false }, { isWorking: false, asks: true }, { isWorking: false, asks: false }]
  expect(moods.map(m => strips(m, 1).some(s => s.color === '#FACC15'))).toEqual([false, true, false])
  for (const m of moods) {
    expect(JSON.stringify(body(m, 0).map(s => s.points[0]?.map(v => v.toFixed(3))))).toBe(JSON.stringify(body(m, 2 * Math.PI - 1e-9).map(s => s.points[0]?.map(v => v.toFixed(3)))))
    for (let phase = 0; phase < 6.28; phase += 0.4) {
      const all = strips(m, phase)
      expect(all.length < 500).toBe(true)
      expect(all.every(s => s.top > -0.2 && s.top + s.height < 6.1 && s.left > -0.3 && s.left + s.width < 18.3)).toBe(true)
    }
    // The engine takes no image longer than this.
    expect(svg(m).length < 131_072).toBe(true)
    // One picture that bends, not a row of stills; at work a second one for the somersault.
    expect(svg(m).split('attributeName="opacity"').length - 1).toBe(m.isWorking ? 2 : 0)
  }
})

test('about every half minute of work it turns a somersault, inside its room and back to where it was', () => {
  const m = { isWorking: true, asks: false }
  const ends = (trick: number) => JSON.stringify(body(m, 0, trick).map(s => s.points[0]?.map(v => v.toFixed(2))))
  expect(ends(1e-9)).toBe(ends(0))
  expect(ends(1 - 1e-9)).toBe(ends(0))
  let turned = 0
  for (let rounds = 0; rounds < TRICK.every; rounds += 0.1) {
    const trick = trickAt(m, rounds)
    expect(trickAt({ isWorking: false, asks: false }, rounds) + trickAt({ isWorking: true, asks: true }, rounds)).toBe(0)
    if (trick === 0) continue
    turned += 1
    const all = strips(m, (rounds % 1) * 2 * Math.PI, trick)
    expect(all.length < 500 && all.every(s => s.top > -0.2 && s.top + s.height < 6.1 && s.left > -0.3 && s.left + s.width < 18.3)).toBe(true)
  }
  expect(Math.abs(turned - TRICK.takes * 10) < 2).toBe(true)
})

test('the wave runs from the nose through the body to the tail', () => {
  const m = { isWorking: true, asks: false }
  // The round in which a point of the back stands highest; the outline goes from the tail to the nose.
  const backs = Array.from({ length: 32 }, (_, n) => body(m, n / 5)[3]?.points.map(p => p[1]) ?? [])
  const highest = (i: number) => backs.reduce((best, b, n) => (b[i]! < backs[best]![i]! ? n : best), 0) / 5
  const after = (i: number) => (highest(i) - highest(24) + 2 * Math.PI) % (2 * Math.PI)
  expect(after(12) > 0.5).toBe(true)
  expect(after(0) > after(12) + 0.5).toBe(true)
})

test('with room beside the message box the row above stays away', async ($, on) => {
  engine(on, { 'chat:one': { cacheAt: NOW, removed: 0, compacts: 0, asks: true } })
  await start($)
  const props = { maxColumns: 60, floatRows: 20, floatColumns: 100, isWorking: false, view: { kind: 'main' } }
  for (const surface of ['desktop', 'terminal']) {
    const beside = await $.ui.mount({ plugin: 'beluga', component: 'BesidePrompt', surface, props } as never)
    expect(await beside.find({ type: 'Text', text: /60m/, in: 'beside' } as never)).toBeDefined()
    await beside.unmount()
  }
  const narrow = await $.ui.mount({ plugin: 'beluga', component: 'BesidePrompt', surface: 'desktop', props: { ...props, maxColumns: 10 } } as never)
  expect(await narrow.find({ type: 'Client' } as never)).toBeUndefined()
  await narrow.unmount()
})
