import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Kept, Limit } from '../types'
import type { Part } from './beside'
import { BOARD, BUSY, earlier, LANGUAGE } from './own'
import { svg, WIDE } from './picture'

const EMPTY: Kept = { cacheAt: null, removed: 0, compacts: 0, asks: false }
const limits = atom({ plugin: 'beluga', key: 'limits' } as const, [] as Limit[])
const tokens = atom({ plugin: 'beluga', key: 'tokens' } as const, 0)
const kept = atom({ plugin: 'beluga', key: 'kept' } as const, EMPTY)
const status = atom({ plugin: 'beluga', key: 'status' } as const, 'idle' as 'busy' | 'waiting' | 'idle')
const isExtraBusy = atom({ plugin: 'beluga', key: 'isExtraBusy' } as const, false)
// True once the place beside the message box had room: the row above the prompt then stays away.
const isBeside = atom({ plugin: 'beluga', key: 'isBeside' } as const, false)
// Counts half minutes, so the minutes of the cache are drawn again.
const tick = atom({ plugin: 'beluga', key: 'tick' } as const, 0)

const TEXTS = {
  en: {
    cache: 'Cache', cold: 'cold', min: 'm', context: 'Context', compacts: (n: number) => ` (${n}×)`, week: 'Week',
    board: 'Board', noBoard: 'The board did not open',
    work: 'Working', ask: 'Waiting for your answer', sleep: 'Nothing open',
  },
  tr: {
    cache: 'Önbellek', cold: 'soğuk', min: 'dk', context: 'Bağlam', compacts: (n: number) => ` (${n}×)`, week: 'Hafta',
    board: 'Tablo', noBoard: 'Tablo açılamadı',
    work: 'Çalışıyor', ask: 'Senden cevap bekliyor', sleep: 'Açık iş yok',
  },
} as const

const WEEK = 7 * 86_400_000

// True when the last lines of an answer leave something to the person: a question, or a plain "tell me".
export const waitsForPerson = (answer: string) => {
  const end = answer.replace(/```[\s\S]*?(```|$)/g, '').replace(/^#+ .*$/gm, '').trim().slice(-600)
  // Agents that close with a box say it outright: 🏁 nothing open, 🟨 or 🟥 something is.
  if (end.includes('🏁')) return false
  return /🟨|🟥/u.test(end) ||
    // The question closes its paragraph or has its choices listed below. "Why? Because..." answers itself.
    /\?["”»)*_ \t]*(?=\s*$|\r?\n[ \t]*\r?\n|\r?\n[ \t]*(?:[-*•]|\d+[.)])[ \t])/.test(end) ||
    /\b(let me know|tell me|your call|say the word|waiting for you|söyle|onay ver|dersen|onaylarsan|bekliyorum|yazman yeter)\b|["”*]\s*yaz\b/iu.test(end)
}

// Points of the week used beyond an even pace; below zero there is room left.
export const paceOf = (used: number, resetsAt: string, now: number) => {
  const passed = Math.min(1, Math.max(0, 1 - (Date.parse(resetsAt) - now) / WEEK))
  return Math.round(used - passed * 100)
}

const short = (n: number, isTr: boolean) => {
  if (n < 1_000_000) return `${Math.round(n / 1000)}k`
  const m = (n / 1_000_000).toFixed(1)
  return `${isTr ? m.replace('.', ',') : m}M`
}

// Beside the message box: the mascot, a gap and the longest line, always the same width.
const ROOM = WIDE + 1 + 22

// Kept per chat, so an old chat that still waits for an answer says so after a restart.
async function keep($: EngineInterface, change: Partial<Kept>) {
  await update($, kept, k => ({ ...k, ...change }))
  await $.store.set(`chat:${await $.session.id()}`, await read($, kept))
}

async function saveLimits($: EngineInterface, next: readonly Limit[]) {
  // Empty until this run's first answer: the last reading stays.
  if (next.length === 0) return
  const list = next.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt }))
  await update($, limits, () => list)
  await $.store.set('lastLimits', { list })
}

type Texts = (typeof TEXTS)['en' | 'tr']

async function openBoard($: EngineInterface, noBoard: string) {
  if (!BOARD) return
  const out = await $.process.run(BOARD, { timeoutMs: 180_000 }).catch(() => null)
  const page = out?.stdout.trim().split(/\r?\n/).pop() ?? ''
  if (page.endsWith('.html')) await $.process.run(['cmd', '/c', 'start', '', page])
  else $.ui.toast(noBoard)
}

// What there is to show: one list of colored parts for each line.
async function look($: EngineInterface, t: Texts, cacheMinutes: number) {
  await read($, tick)
  const now = await $.clock.now()
  const k = await read($, kept)
  const state = await read($, status)
  const agents = (await $.agent.list().catch(() => [])).filter(a => a.status === 'running')
  const isWorking = state === 'busy' || agents.length > 0 || (await read($, isExtraBusy))
  const asks = state === 'waiting' || (state !== 'busy' && k.asks)
  const minutes = state === 'busy' ? cacheMinutes : k.cacheAt === null ? 0 : Math.max(0, cacheMinutes - Math.floor((now - k.cacheAt) / 60_000))
  const week = (await read($, limits)).find(l => l.kind === 'seven_day')
  const pace = week?.resetsAt && Date.parse(week.resetsAt) > now ? paceOf(week.percentUsed, week.resetsAt, now) : undefined
  const isTr = t === TEXTS.tr
  const lines: Part[][] = [
    [{ text: `${t.cache} `, color: 'subtle' }, { text: minutes > 0 ? `${minutes}${t.min}` : t.cold, color: minutes === 0 ? 'error' : minutes <= cacheMinutes / 4 ? 'warning' : 'success' }],
    [{ text: `${t.context} `, color: 'subtle' }, { text: short((await read($, tokens)) + k.removed, isTr), color: 'text' },
      ...(k.compacts > 0 ? [{ text: t.compacts(k.compacts), color: 'inactive' }] : [])],
    ...(week === undefined ? [] : [[
      { text: `${t.week} `, color: 'subtle' }, { text: isTr ? `%${week.percentUsed}` : `${week.percentUsed}%`, color: week.percentUsed >= 90 ? 'error' : 'text' },
      // Plus: more used than an even pace would have by now. Minus: that much is still in hand.
      ...(pace === undefined ? [] : [{ text: pace > 0 ? ` +${pace}` : pace < 0 ? ` −${-pace}` : ' ±0', color: pace > 0 ? 'warning' : 'success' }]),
    ]]),
  ]
  return { lines, isWorking, asks, name: asks ? t.ask : isWorking ? t.work : t.sleep }
}

export const register: Register = (on, options) => {
  const t = TEXTS[(options?.language as 'en' | 'tr' | undefined) ?? LANGUAGE] ?? TEXTS.en
  const cacheMinutes = Number(options?.cacheMinutes) || 60

  on('session.start', async ($, e, next) => {
    const result = await next(e)
    const id = await $.session.id()
    const saved = ((await $.store.get(`chat:${id}`).catch(() => undefined)) ?? (await earlier(key => $.store.get(key), id).catch(() => undefined))) as Partial<Kept> | undefined
    if (saved) await update($, kept, () => ({ ...EMPTY, ...saved }))
    const last = (await $.store.get('lastLimits').catch(() => undefined)) as { list?: Limit[] } | undefined
    if (last?.list && (await read($, limits)).length === 0) await update($, limits, () => last.list ?? [])
    const refresh = async () => {
      const usage = await $.session.usage()
      await saveLimits($, usage.rateLimits)
      await update($, tokens, n => usage.context.tokens ?? n)
      const busy = BUSY
      if (busy) {
        const files = await $.fs.list(busy.folder).catch(() => [])
        await update($, isExtraBusy, () => files.some(f => f.name.startsWith(busy.prefix)))
      }
      await update($, tick, n => (n + 1) % 1000)
    }
    await refresh().catch(() => undefined)
    // The engine's own numbers. No model call, and nothing enters the chat.
    $.clock.every(30_000, () => void refresh().catch(() => undefined))
    return result
  })

  on('session.state', async ($, e, next) => {
    await update($, status, () => e.status).catch(() => undefined)
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    if (e.changed.includes('rateLimits')) await saveLimits($, e.rateLimits)
    if (e.changed.includes('context') && e.context.tokens !== undefined) await update($, tokens, () => e.context.tokens ?? 0)
    return next(e)
  })

  on('session.compact', async ($, e, next) => {
    const before = await read($, tokens).catch(() => 0)
    const result = await next(e)
    if (e.agentId === undefined && !('skip' in result)) try {
      const gone = (result.tokensBefore ?? before) - (result.tokensAfter ?? 0)
      const k = await read($, kept)
      if (gone > 0) await keep($, { removed: k.removed + gone, compacts: k.compacts + 1 })
    } catch {
      // Counting only.
    }
    return result
  })

  on('turn.start', async ($, e, next) => {
    if (e.agentId === undefined) {
      await update($, status, () => 'busy' as const)
      await keep($, { asks: false }).catch(() => undefined)
    }
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) {
      await update($, status, () => 'idle' as const)
      // A turn that broke off or failed also leaves something open.
      await keep($, { cacheAt: await $.clock.now(), asks: e.reason !== 'answer' || waitsForPerson(e.answer) }).catch(() => undefined)
    }
    return next(e)
  })

  on('ui.message', async ($, e, next) => {
    if ((e.data as { type?: string } | null)?.type === 'board') await openBoard($, t.noBoard)
    return next(e)
  })

  on('ui.render', { component: 'BesidePrompt' }, async ($, e, next) => {
    const hasRoom = e.props.maxColumns >= ROOM
    // A drawing must not write, so the note follows right after it.
    if ((await read($, isBeside)) !== hasRoom) $.clock.after(0, () => void update($, isBeside, () => hasRoom).catch(() => undefined))
    if (!hasRoom) return next(e)
    const ui = $.ui.resolve(e)
    if (!('Client' in ui)) return next(e)
    const { Client } = ui
    const v = await look($, t, cacheMinutes)
    const lines = BOARD ? [...v.lines, [{ text: t.board, color: 'suggestion' }]] : v.lines
    return <Client key="beside" module="./beside.tsx" width={ROOM} height={6}
      props={{ lines, isWorking: v.isWorking, asks: v.asks, hasBoard: BOARD !== null, isTerminal: e.surface === 'terminal' }} />
  })

  // Where nothing fits beside the message box, on a phone for example: one row above it.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey || ((e.surface === 'desktop' || e.surface === 'terminal') && (await read($, isBeside)))) return next(e)
    const ui = $.ui.resolve(e)
    const { Box, Text, Button } = ui
    const Svg = 'Svg' in ui ? ui.Svg : undefined
    const v = await look($, t, cacheMinutes)
    return (
      <Box flexDirection="row" flexWrap="wrap" alignItems="center" width="100%">
        <Box key="mascot" marginRight={2}>
          {Svg
            ? <Svg key={v.name} source={svg(v)} alt={v.name} width={52} height={40} isInteractive />
            : <Text color={v.asks ? 'warning' : 'claude'}>{v.asks ? '(?)' : v.isWorking ? '(o_o)' : '(-_-)'}</Text>}
        </Box>
        {v.lines.map((line, i) => (
          <Box key={`l${i}`} flexDirection="row" marginRight={2}>{line.map((p, j) => <Text key={`p${j}`} color={p.color}>{p.text}</Text>)}</Box>
        ))}
        {BOARD && e.surface === 'desktop' ? <Button key="board" plain label={t.board} onPress={() => openBoard($, t.noBoard)} /> : null}
      </Box>
    )
  })
}
