import { HEIGHT, roundOf, shapes, WIDTH } from './mascot'
import type { Mood, Shape } from './mascot'

export type { Mood }
// Room for the mascot in character cells.
export const WIDE = 18
export const HIGH = 6

// Where a column at x runs through a shape: pairs of top and bottom.
const spans = (s: Shape, x: number) => {
  const hits: number[] = []
  s.points.forEach(([ax, ay], i) => {
    const [bx, by] = s.points[(i + 1) % s.points.length] ?? [ax, ay]
    if ((ax <= x) !== (bx <= x)) hits.push(ay + ((x - ax) / (bx - ax)) * (by - ay))
  })
  hits.sort((a, b) => a - b)
  return hits.flatMap((y, i) => (i % 2 === 0 && hits[i + 1] !== undefined ? [[y, hits[i + 1] as number] as const] : []))
}

export type Strip = { left: number; top: number; width: number; height: number; color: string }
const STEP = 1.3

// Thin upright strips, for a place that knows boxes but no images. Sizes are in cells.
export const strips = (mood: Mood, phase: number): Strip[] => shapes(mood, phase).flatMap(s => {
  const xs = s.points.map(p => p[0])
  const from = Math.floor(Math.min(...xs) / STEP)
  const to = Math.ceil(Math.max(...xs) / STEP)
  return Array.from({ length: Math.max(0, to - from) }, (_, i) => (from + i + 0.5) * STEP).flatMap(x =>
    spans(s, x).map(([top, bottom]) => ({
      left: ((x - STEP / 2) / WIDTH) * WIDE, top: (top / HEIGHT) * HIGH, color: s.color,
      // A hair wider than its step, so no gap shines through.
      width: ((STEP + 0.3) / WIDTH) * WIDE, height: ((bottom - top) / HEIGHT) * HIGH,
    })))
})

// The terminal: one color for each half of a character cell.
export const halves = (mood: Mood, phase: number): (string | null)[][] => {
  const all = shapes(mood, phase)
  return Array.from({ length: HIGH * 2 }, (_, row) => Array.from({ length: WIDE }, (_, col) => {
    const x = ((col + 0.5) / WIDE) * WIDTH
    const y = ((row + 0.5) / (HIGH * 2)) * HEIGHT
    return all.reduce<string | null>((c, s) => (spans(s, x).some(([a, b]) => y >= a && y <= b) ? s.color : c), null)
  }))
}

const FRAMES = 10
const path = (s: Shape | undefined) => (s ? `M${s.points.map(p => p.map(v => v.toFixed(1)).join(' ')).join('L')}Z` : 'M0 0Z')

// The same mascot as one animated image.
export const svg = (mood: Mood) => {
  const frames = Array.from({ length: FRAMES + 1 }, (_, i) => shapes(mood, ((i % FRAMES) / FRAMES) * 2 * Math.PI))
  const count = Math.max(...frames.map(f => f.length))
  const isSteady = frames.every(f => f.length === count)
  const dur = `${roundOf(mood)}s`
  const body = isSteady
    ? Array.from({ length: count }, (_, k) => `<path fill="${frames[0]?.[k]?.color}" d="${path(frames[0]?.[k])}"><animate attributeName="d" dur="${dur}" repeatCount="indefinite" values="${frames.map(f => path(f[k])).join(';')}"/></path>`).join('')
    : frames.slice(0, FRAMES).map((f, i) => `<g opacity="${i === 0 ? 1 : 0}">${f.map(s => `<path fill="${s.color}" d="${path(s)}"/>`).join('')}` +
      `<animate attributeName="opacity" calcMode="discrete" dur="${dur}" repeatCount="indefinite" values="${Array.from({ length: FRAMES }, (_, j) => (i === j ? 1 : 0)).join(';')}"/></g>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" width="${WIDTH}" height="${HEIGHT}">${body}</svg>`
}
