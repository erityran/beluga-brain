import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Kept, Limit } from '../types'
import { BOARD, BODY, BUSY, COLOR, earlier, LANGUAGE } from './own'

const EMPTY: Kept = { cacheAt: null, removed: 0, compacts: 0, asks: false }
const limits = atom({ plugin: 'brainery-band', key: 'limits' } as const, [] as Limit[])
const tokens = atom({ plugin: 'brainery-band', key: 'tokens' } as const, 0)
const kept = atom({ plugin: 'brainery-band', key: 'kept' } as const, EMPTY)
const status = atom({ plugin: 'brainery-band', key: 'status' } as const, 'idle' as 'busy' | 'waiting' | 'idle')
const isExtraBusy = atom({ plugin: 'brainery-band', key: 'isExtraBusy' } as const, false)
// Counts half minutes, so the minutes of the cache are drawn again.
const tick = atom({ plugin: 'brainery-band', key: 'tick' } as const, 0)

const TEXTS = {
  en: {
    cache: 'Cache', cold: 'cold', min: 'm', context: 'Context', compacts: (n: number) => ` · ${n} compacted`, week: 'Week',
    ahead: (n: number) => `${n}% ahead`, behind: (n: number) => `${n}% behind`, even: 'on pace', board: 'Board', noBoard: 'The board did not open',
    work: 'Working', ask: 'Waiting for your answer', sleep: 'Nothing open',
  },
  tr: {
    cache: 'Önbellek', cold: 'soğuk', min: 'dk', context: 'Bağlam', compacts: (n: number) => ` · ${n} sıkıştırma`, week: 'Hafta',
    ahead: (n: number) => `%${n} ileride`, behind: (n: number) => `%${n} geride`, even: 'tam yerinde', board: 'Tablo', noBoard: 'Tablo açılamadı',
    work: 'Çalışıyor', ask: 'Senden cevap bekliyor', sleep: 'Açık iş yok',
  },
} as const

const WEEK = 7 * 86_400_000

// True when the last lines of an answer leave something to the person: a question, or a plain "tell me".
export const waitsForPerson = (answer: string) => {
  const end = answer.replace(/```[\s\S]*?(```|$)/g, '').trim().slice(-600)
  // Agents that close with a box say it outright: 🏁 nothing open, 🟨 or 🟥 something is.
  if (end.includes('🏁')) return false
  return /🟨|🟥/u.test(end) ||
    /\?["”»)*_\s]*$/m.test(end) ||
    /\b(let me know|tell me|your call|say the word|waiting for you|söyle|dersen|onaylarsan|bekliyorum|yazman yeter)\b|["”*]\s*yaz\b/iu.test(end)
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

const DARK = '#1F1F1F'
const loop = (attr: string, values: string, dur: string, begin = '0s') =>
  `<animate attributeName="${attr}" values="${values}" dur="${dur}" begin="${begin}" repeatCount="indefinite"/>`
const box = (x: number, y: number, w: number, h: number, fill: string, inner = '') =>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${fill}">${inner}</rect>`

export const drawing = (isWorking: boolean, asks: boolean) => {
  const screen = isWorking
    ? box(22, 11, 7, 5, '#1B1B1B') + [4, 3, 5].map((w, i) => `<rect x="23" y="${12 + i * 1.3}" height="0.6" width="0" fill="${i === 1 ? '#8FD18F' : COLOR}">` +
      `<animate attributeName="width" values="0;${w};${w};0" keyTimes="0;0.4;0.9;1" dur="1.8s" begin="${i * 0.4}s" repeatCount="indefinite"/></rect>`).join('')
    : box(22, 11, 7, 5, '#0A0A0A')
  const isAwake = isWorking || asks
  const eyes = isAwake ? box(10, 13, 1, 2, DARK) + box(15, 13, 1, 2, DARK) : box(8, 14, 2, 1, DARK) + box(14, 14, 2, 1, DARK)
  const arms = [[4, '14;13.4;14'], [18, '13.4;14;13.4']].map(([x, v]) => box(x as number, 14, 2, 1, COLOR, isWorking ? loop('y', v as string, '0.3s') : '')).join('')
  // The question mark is made of boxes, so it looks the same in every font.
  const mark = `<g>${[[10.5, 2], [11.5, 2], [12.5, 2], [13.5, 3], [13.5, 4], [12.5, 5], [11.5, 6], [11.5, 8]].map(([x, y]) => box(x as number, y as number, 1, 1, '#FACC15')).join('')}` +
    `<animateTransform attributeName="transform" type="translate" values="0 0;0 -0.7;0 0" dur="1.4s" repeatCount="indefinite"/></g>`
  const dream = ['z', 'Z'].map((z, i) => `<text x="${8 + i * 3}" y="9" font-family="monospace" font-size="${3 + i}" fill="#9AA0A6" opacity="0">${z}` +
    `${loop('y', '9;5', '2.4s', `${i * 1.2}s`)}${loop('opacity', '0;1;0', '2.4s', `${i * 1.2}s`)}</text>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="3 1 28 20" width="56" height="40" shape-rendering="crispEdges" style="background:transparent">` +
    box(7, 20, 10, 1, DARK) + [7, 9, 14, 16].map(x => box(x, 17, 1, 3, COLOR)).join('') + BODY +
    box(21, 10, 9, 7, '#5F6B73') + box(24.5, 17, 2, 2, '#5F6B73') + box(23, 19, 5, 1, '#5F6B73') + screen + eyes + arms + (asks ? mark : isWorking ? '' : dream) + `</svg>`
}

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

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const ui = $.ui.resolve(e)
    const { Box, Text, Button } = ui
    const Svg = 'Svg' in ui ? ui.Svg : undefined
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
    const item = (key: string, label: string, value: string, color: string, more = '') => (
      <Box key={key} flexDirection="row" marginRight={2}>
        <Text color="subtle">{`${label} `}</Text>
        <Text color={color} bold>{value}</Text>
        <Text color="inactive">{more}</Text>
      </Box>
    )
    const board = BOARD
    const mood = asks ? t.ask : isWorking ? t.work : t.sleep
    return (
      <Box flexDirection="row" flexWrap="wrap" justifyContent="flex-end" alignItems="center" width="100%">
        {item('cache', t.cache, minutes > 0 ? `${minutes}${t.min}` : t.cold, minutes === 0 ? 'error' : minutes <= cacheMinutes / 4 ? 'warning' : 'success')}
        {item('context', t.context, short((await read($, tokens)) + k.removed, isTr), 'text', k.compacts > 0 ? t.compacts(k.compacts) : '')}
        {week === undefined ? null : item('week', t.week, isTr ? `%${week.percentUsed}` : `${week.percentUsed}%`, week.percentUsed >= 90 ? 'error' : 'text')}
        {pace === undefined ? null : (
          <Box key="pace" marginRight={2}>
            <Text color={pace > 0 ? 'warning' : 'success'}>{pace > 0 ? t.ahead(pace) : pace < 0 ? t.behind(-pace) : t.even}</Text>
          </Box>
        )}
        {board && e.surface === 'desktop' ? (
          <Button key="board" plain label={t.board} onPress={async () => {
            const out = await $.process.run(board, { timeoutMs: 180_000 }).catch(() => null)
            const page = out?.stdout.trim().split(/\r?\n/).pop() ?? ''
            if (page.endsWith('.html')) await $.process.run(['cmd', '/c', 'start', '', page])
            else $.ui.toast(t.noBoard)
          }} />
        ) : null}
        <Box key="mascot" marginLeft={1}>
          {Svg
            ? <Svg key={mood} source={drawing(isWorking, asks)} alt={mood} width={45} height={32} isInteractive />
            : <Text color={asks ? 'warning' : 'claude'}>{asks ? '(?)' : isWorking ? '(o_o)' : '(-_-)'}</Text>}
        </Box>
      </Box>
    )
  })
}
