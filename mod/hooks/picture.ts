import { behind, body, doesTricks, HEIGHT, roundOf, shapes, TRICK, WIDTH } from './mascot'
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
export const strips = (mood: Mood, phase: number, trick = 0): Strip[] => shapes(mood, phase, trick).flatMap(s => {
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
export const halves = (mood: Mood, phase: number, trick = 0): (string | null)[][] => {
  const all = shapes(mood, phase, trick)
  return Array.from({ length: HIGH * 2 }, (_, row) => Array.from({ length: WIDE }, (_, col) => {
    const x = ((col + 0.5) / WIDE) * WIDTH
    const y = ((row + 0.5) / (HIGH * 2)) * HEIGHT
    return all.reduce<string | null>((c, s) => (spans(s, x).some(([a, b]) => y >= a && y <= b) ? s.color : c), null)
  }))
}

// Twelve, so that bubbles and letters start again exactly on a frame.
const FRAMES = 12
// Each point as the way from the one before, in tenths: the image may not be longer than 131072 characters.
const path = (s: Shape | undefined) => {
  const p = (s?.points ?? [[0, 0]]).map(xy => xy.map(v => Math.round(v * 10)))
  const ways = p.slice(1).flatMap((b, i) => b.map((v, k) => v - (p[i]?.[k] ?? 0)))
  return `M${(p[0] ?? []).map(v => v / 10).join(' ')}l${ways.map(v => `${v < 0 ? '-' : ' '}${String(Math.abs(v) / 10).replace(/^0\./, '.')}`).join('').trim()}z`
}
const pictures = (count: number, draw: (part: number) => Shape[]) => Array.from({ length: count }, (_, i) => draw(i / count))
const loop = (name: string, seconds: number, values: (string | number)[], more = '') =>
  `<animate attributeName="${name}" dur="${seconds.toFixed(2)}s" repeatCount="indefinite" values="${values.join(';')}"${more}/>`

// Shapes that go from picture to picture and start again.
const film = (frames: Shape[][], seconds: number) => {
  const [first = []] = frames
  if (frames.every(f => f.length === first.length))
    return first.map((s, k) => `<path fill="${s.color}" d="${path(s)}">${loop('d', seconds, [...frames, first].map(f => path(f[k])))}</path>`).join('')
  // Not the same shapes in each picture: one still after the other.
  return frames.map((f, i) => `<g opacity="${i === 0 ? 1 : 0}">${f.map(s => `<path fill="${s.color}" d="${path(s)}"/>`).join('')}${loop('opacity', seconds, frames.map((_, j) => (i === j ? 1 : 0)), ' calcMode="discrete"')}</g>`).join('')
}

// The same mascot as one animated image.
export const svg = (mood: Mood) => {
  const round = roundOf(mood)
  const phase = (rounds: number) => (rounds % 1) * 2 * Math.PI
  const { every, from, takes } = TRICK
  // Two films lie on each other: the usual one, and the somersault that shows only when its time has come.
  const when = (usual: number, inside: string) =>
    `<g opacity="${usual}">${loop('opacity', round * every, [usual, 1 - usual, usual], ` calcMode="discrete" keyTimes="0;${(from / every).toFixed(5)};${((from + takes) / every).toFixed(5)}"`)}${inside}</g>`
  const usual = film(pictures(FRAMES, k => body(mood, phase(k))), round)
  const all = film(pictures(FRAMES, k => behind(mood, phase(k))), round) +
    (doesTricks(mood) ? when(1, usual) + when(0, film(pictures(FRAMES + 4, k => body(mood, phase(k * takes), k)), round * takes)) : usual)
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" width="${WIDTH}" height="${HEIGHT}">${all}</svg>`
}
