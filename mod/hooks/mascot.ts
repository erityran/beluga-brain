// The mascot: a beluga. It is made of closed shapes, each a color and its corner points, painted one over the other
// in a field 130 wide and 100 high. `phase` runs from 0 to 2π and starts again, so a movement made of sines has no jump.
// To have another mascot, write another `behind` and `body`. Everything else stays as it is.
export type Mood = { isWorking: boolean; asks: boolean }
export type Point = [number, number]
export type Shape = { color: string; points: Point[] }

export const WIDTH = 130
export const HEIGHT = 100
// Seconds one round takes.
export const roundOf = (m: Mood) => (m.isWorking ? 1.7 : m.asks ? 3 : 5)

// While it works it turns a somersault now and then: how many rounds from one to the next, in which round of these it
// starts and how many it takes. 18 rounds of 1.7 seconds are half a minute. Keep the first two multiples of the third.
export const TRICK = { every: 18, from: 8, takes: 2 }
export const doesTricks = (m: Mood) => m.isWorking && !m.asks
// How far the somersault is after so many rounds: 0 before and after, and in between on its way to 1.
export const trickAt = (m: Mood, rounds: number) => {
  const k = ((rounds % TRICK.every) - TRICK.from) / TRICK.takes
  return doesTricks(m) && k > 0 && k < 1 ? k : 0
}

const mix = (table: Point[], u: number) => {
  const i = Math.max(1, table.findIndex(([x]) => x >= u))
  const [x0, y0] = table[i - 1] ?? [0, 0]
  const [x1, y1] = table[i] ?? [1, 0]
  const k = (u - x0) / (x1 - x0 || 1)
  return y0 + (y1 - y0) * (k * k * (3 - 2 * k) * 0.5 + k * 0.5)
}
const circle = (x: number, y: number, r: number, color: string): Shape =>
  ({ color, points: Array.from({ length: 12 }, (_, i): Point => [x + r * Math.cos((i * Math.PI) / 6), y + r * Math.sin((i * Math.PI) / 6)]) })
// A closed line through the points, rounded.
const round = (p: Point[]): Point[] => p.flatMap((b, i) => {
  const n = p.length
  const a = p[(i + n - 1) % n] ?? b
  const c = p[(i + 1) % n] ?? b
  const d = p[(i + 2) % n] ?? b
  return [0, 0.25, 0.5, 0.75].map((t): Point => [0, 1].map(k => {
    const [w, x, y, z] = [a[k] ?? 0, b[k] ?? 0, c[k] ?? 0, d[k] ?? 0]
    return 0.5 * (2 * x + (y - w) * t + (2 * w - 5 * x + 4 * y - z) * t * t + (3 * x - w - 3 * y + z) * t * t * t)
  }) as Point)
})
const turn = (p: Point[], angle: number, x: number, y: number): Point[] =>
  p.map(([a, b]) => [x + a * Math.cos(angle) - b * Math.sin(angle), y + a * Math.sin(angle) + b * Math.cos(angle)])
const pen = (p: Point[], w: number, color: string): Shape[] => p.flatMap(([x, y], i) => {
  const next = p[i + 1]
  if (!next) return [circle(x, y, w / 2, color)]
  const l = Math.hypot(next[0] - x, next[1] - y) || 1
  const [nx, ny] = [((next[1] - y) / l) * (w / 2), (-(next[0] - x) / l) * (w / 2)]
  return [circle(x, y, w / 2, color), { color, points: [[x + nx, y + ny], [next[0] + nx, next[1] + ny], [next[0] - nx, next[1] - ny], [x - nx, y - ny]] as Point[] }]
})

const LINE = '#8AA3B3'
const SKIN = '#F1F6F9'
const SHADE = '#CBDAE4'
const DARK = '#22303A'
// Along the body, tail 0 to nose 1: how far the back and the belly are from the middle.
const BACK: Point[] = [[0, 0.8], [0.05, 2.8], [0.12, 4], [0.28, 10], [0.42, 16.5], [0.56, 20], [0.68, 20], [0.76, 18.6], [0.84, 20], [0.91, 18.5], [0.96, 13], [0.985, 7], [1, 1]]
const BELLY: Point[] = [[0, 0.8], [0.05, 2.8], [0.12, 4], [0.28, 9.5], [0.42, 15.5], [0.56, 19], [0.7, 18], [0.8, 14.5], [0.88, 10.5], [0.95, 8], [0.985, 6], [1, 2]]

// The body in the water: a wave that starts at the nose, runs back and grows until it leaves at the fluke. That order is
// what pushes a whale forward; a wave the other way, or a tail that swings alone, looks like wagging.
const LONG = 104
const PARTS = 24
type Place = { x: number; y: number; angle: number }
// How long the way around the somersault is, and how far the body has turned at a point of it.
const LOOP = 190
const around = (way: number) => {
  const k = Math.max(0, Math.min(1, way / LOOP))
  return -2 * Math.PI * (0.65 * k + 0.35 * k * k * (3 - 2 * k))
}
// The middle of a somersault: 0 outside of it, 1 where the body is rolled up most.
const rolled = (trick: number) => Math.sin(Math.PI * trick) ** 2
const swim = (m: Mood, phase: number, trick: number) => {
  // Rolled up it hardly kicks, or the neck would fold.
  const kick = (m.isWorking ? 1 : m.asks ? 0.3 : 0.2) * (1 - 0.9 * rolled(trick))
  // s runs from the nose 0 to the fluke 1. The shoulders move least.
  const y = (s: number) => 62 + kick * (5 - 7 * s + 15.5 * s * s) * Math.sin(phase - 3.5 * s)
  const lean = (s: number) => Math.asin(Math.max(-0.8, Math.min(0.8, (y(s - 0.01) - y(s + 0.01)) / (0.02 * LONG))))
  // The body bends but never stretches. In a somersault every part follows the nose around the same loop.
  const line = (turned: (s: number) => number): Place[] => {
    const spine: Place[] = []
    let [x, at] = [122 + kick * 1.2 * Math.sin(2 * phase), y(0)]
    for (let i = 0; i <= PARTS; i++) {
      const s = i / PARTS
      spine.push({ x, y: at, angle: lean(s) + turned(s) })
      const next = lean(s + 0.5 / PARTS) + turned(s + 0.5 / PARTS)
      x -= (LONG / PARTS) * Math.cos(next)
      at -= (LONG / PARTS) * Math.sin(next)
    }
    return spine.reverse()
  }
  const spine = line(() => 0)
  if (trick > 0) {
    const curled = line(s => around((LOOP + LONG) * trick - LONG * s))
    // The picture stays on its middle.
    const middle = (key: 'x' | 'y') => (spine.reduce((n, p) => n + p[key], 0) - curled.reduce((n, p) => n + p[key], 0)) / (PARTS + 1)
    const [dx, dy] = [middle('x'), middle('y')]
    spine.splice(0, spine.length, ...curled.map(p => ({ ...p, x: p.x + dx, y: p.y + dy })))
  }
  // u runs from the tail 0 to the nose 1, like the tables above.
  return (u: number): Place => {
    const i = Math.min(PARTS - 1, Math.floor(u * PARTS))
    const k = u * PARTS - i
    const a = spine[i]!
    const b = spine[i + 1]!
    return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, angle: a.angle + (b.angle - a.angle) * k }
  }
}
// 0 at both ends of a way, so what drifts by comes and goes without a jump.
const fade = (k: number) => Math.max(0, Math.min(1, k / 0.15, (0.9 - k) / 0.15))

// What is behind it: the question mark, the bubbles or the letters of sleep.
export const behind = (m: Mood, phase: number): Shape[] => {
  const signY = 4 + Math.sin(phase) * 2
  return m.asks
    ? [...pen([[-6.5, 6], [-5.5, 1.8], [-2, -0.8], [2.2, -0.6], [5.4, 2], [5.8, 6], [3.2, 9.4], [0.4, 12], [0, 15.6]].map(([x, y]): Point => [105 + (x ?? 0), signY + (y ?? 0)]), 3.8, '#FACC15'), circle(105, signY + 22.5, 2.5, '#FACC15')]
    : m.isWorking
      // Bubbles leave the head and stay behind: the water goes by.
      ? [0, 1, 2, 3].map(i => {
        const k = (phase / (2 * Math.PI) + i / 4) % 1
        return circle(112 - k * 96, 36 - 26 * Math.sqrt(k) + (i % 2) * 7 + Math.sin(k * 9 + i) * 1.5, 0.01 + fade(k) * (1.6 + (i % 3) * 0.8), '#7CC5EA')
      })
      : [0, 1].flatMap(i => {
        const k = (phase / (2 * Math.PI) + i / 2) % 1
        const s = fade(k) * (2.4 + k * 2.6)
        return pen([[-s, -s], [s, -s], [-s, s], [s, s]].map(([x, y]): Point => [108 + k * 9 + (x ?? 0), 38 - k * 27 + (y ?? 0)]), 0.01 + fade(k) * 1.5, '#9AA7B0')
      })
}

export const body = (m: Mood, phase: number, trick = 0): Shape[] => {
  const kick = m.isWorking ? 1 : m.asks ? 0.3 : 0.2
  const at = swim(m, phase, trick)
  // Points given along and across the body, put where that part of the body is now.
  const on = (u: number, p: number[][], k = 1, tilt = 0): Point[] => {
    const { x, y, angle } = at(u)
    return turn(p.map(([a, b]): Point => [(a ?? 0) * k, (b ?? 0) * k]), angle + tilt, x, y)
  }
  const steps = Array.from({ length: PARTS + 1 }, (_, i) => i / PARTS)
  const side = (across: (u: number) => number, along = 0) => steps.flatMap(u => on(u, [[u === 1 ? along : 0, across(u)]]))
  const outline = (extra: number): Point[] => [...side(u => -mix(BACK, u) - extra, extra), ...side(u => mix(BELLY, u) + extra, extra).reverse()]
  // The fluke is soft and lies flat in the water: its tips drag behind the stroke, and it is seen now wider, now narrower.
  const stroke = kick * Math.cos(phase - 3.5)
  const wide = 1 - 0.3 * Math.abs(stroke)
  const fluke = (k: number) => on(0.02, round([[6, 0], [0, -3], [-10, -13], [-17, -14], [-14, -6], [-11, 0], [-14, 6], [-17, 14], [-10, 13], [0, 3]].map(([x, y]): Point => [x ?? 0, (y ?? 0) * wide])), k, 0.32 * stroke)
  const flipper = (k: number) => {
    const { x, y, angle } = at(0.66)
    const [root] = turn([[0, 12]], angle, x, y)
    return turn(round([[0, -4], [-5, 0], [-11, 9], [-13, 17], [-7, 17], [1, 9], [5, 1]].map(([a, b]): Point => [(a ?? 0) * k, (b ?? 0) * k])), angle + 0.15 + 0.4 * kick * Math.sin(phase - 2.2), root![0], root![1])
  }
  const isAwake = m.isWorking || m.asks
  // Rolled up it needs more height than there is: it goes a little deeper, to the middle of the picture.
  const far = rolled(trick)
  const deep = ([x, y]: Point): Point => [x + (66 - x) * 0.14 * far, y + (62 - y) * 0.14 * far - 12 * far]
  const all: Shape[] = [
    { color: LINE, points: fluke(1.1) }, { color: LINE, points: outline(1.1) },
    { color: SKIN, points: fluke(1) }, { color: SKIN, points: outline(0) },
    { color: SHADE, points: [...side(u => mix(BELLY, u) * (0.45 + 0.25 * Math.sin(u * Math.PI))), ...side(u => mix(BELLY, u)).reverse()] },
    { color: LINE, points: flipper(1.12) }, { color: '#DFE9EF', points: flipper(1) },
    // The smile, the cheek and the eye. The head is stiff, so they move as one.
    ...pen(on(0.85, [[12.8, 3.4], [10.2, 5], [6.6, 4.8], [3.6, 2.8]]), 1.3, '#6F8796'),
    { color: '#F3C9D0', points: on(0.85, round([[-8.4, 3.4], [-5, 1.7], [-1.6, 3.4], [-5, 5.1]])) },
    ...(isAwake
      ? on(0.85, [[0, -3], [0.8, -3.9]]).map(([x, y], i) => circle(x, y, i ? 0.8 : 2.5, i ? '#FFFFFF' : DARK))
      : pen(on(0.85, [[-2.8, -3], [0, -1.6], [2.8, -3]]), 1.2, DARK)),
  ]
  return trick > 0 ? all.map(q => ({ ...q, points: q.points.map(deep) })) : all
}

export const shapes = (m: Mood, phase: number, trick = 0): Shape[] => [...behind(m, phase), ...body(m, phase, trick)]
