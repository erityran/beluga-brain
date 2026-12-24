// The mascot: a beluga. It is made of closed shapes, each a color and its corner points, painted one over the other
// in a field 130 wide and 100 high. `phase` runs from 0 to 2π and starts again, so a movement made of sines has no jump.
// To have another mascot, write another `shapes`. Everything else stays as it is.
export type Mood = { isWorking: boolean; asks: boolean }
export type Point = [number, number]
export type Shape = { color: string; points: Point[] }

export const WIDTH = 130
export const HEIGHT = 100
// Seconds one round takes.
export const roundOf = (m: Mood) => (m.isWorking ? 1.7 : m.asks ? 3 : 5)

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
const BACK: Point[] = [[0, 2.5], [0.12, 4], [0.28, 10], [0.42, 16.5], [0.56, 20], [0.68, 20], [0.76, 18.6], [0.84, 20], [0.91, 18.5], [0.96, 13], [0.985, 7], [1, 1]]
const BELLY: Point[] = [[0, 2.5], [0.12, 4], [0.28, 9.5], [0.42, 15.5], [0.56, 19], [0.7, 18], [0.8, 14.5], [0.88, 10.5], [0.95, 8], [0.985, 6], [1, 2]]

export const shapes = (m: Mood, phase: number): Shape[] => {
  const swing = m.isWorking ? 11 : m.asks ? 3 : 1.5
  const bob = Math.sin(phase) * (m.isWorking ? 2.2 : 1.4)
  const midY = (u: number) => 64 + bob + swing * (1 - u) ** 1.5 * Math.sin(phase - 2.6 * u)
  const atX = (u: number) => 20 + u * 102
  const steps = Array.from({ length: 25 }, (_, i) => i / 24)
  const outline = (extra: number): Point[] => [
    ...steps.map((u): Point => [atX(u) + (u === 1 ? extra : 0), midY(u) - mix(BACK, u) - extra]),
    ...steps.slice().reverse().map((u): Point => [atX(u) + (u === 1 ? extra : 0), midY(u) + mix(BELLY, u) + extra]),
  ]
  const slope = Math.atan2(midY(0.12) - midY(0), atX(0.12) - atX(0))
  const fluke = (k: number) => turn(round([[4, 0], [-3, -4], [-10, -13], [-17, -14], [-14, -6], [-11, 0], [-14, 6], [-17, 14], [-10, 13], [-3, 4]].map(([x, y]): Point => [(x ?? 0) * k, (y ?? 0) * k])), slope * 1.5, atX(0.02), midY(0.02))
  const flip = 0.35 + 0.3 * Math.sin(phase + 1) * (m.isWorking ? 1 : 0.3)
  const flipper = (k: number) => turn(round([[0, -4], [-5, 0], [-11, 9], [-13, 17], [-7, 17], [1, 9], [5, 1]].map(([x, y]): Point => [(x ?? 0) * k, (y ?? 0) * k])), flip - 0.35, atX(0.66), midY(0.66) + 12)
  const eyeX = atX(0.85)
  const eyeY = midY(0.85) - 3
  const isAwake = m.isWorking || m.asks
  const signY = 4 + Math.sin(phase) * 2
  return [
    { color: LINE, points: fluke(1.1) }, { color: LINE, points: outline(1.1) },
    { color: SKIN, points: fluke(1) }, { color: SKIN, points: outline(0) },
    { color: SHADE, points: [...steps.map((u): Point => [atX(u), midY(u) + mix(BELLY, u) * (0.45 + 0.25 * Math.sin(u * Math.PI))]), ...steps.slice().reverse().map((u): Point => [atX(u), midY(u) + mix(BELLY, u)])] },
    { color: LINE, points: flipper(1.12) }, { color: '#DFE9EF', points: flipper(1) },
    // The smile, the cheek and the eye.
    ...pen([0.975, 0.95, 0.915, 0.885].map((u, i): Point => [atX(u), midY(u) + 3.4 + [0, 1.6, 1.4, -0.6][i]!]), 1.3, '#6F8796'),
    { color: '#F3C9D0', points: round([[-3.4, 0], [0, -1.7], [3.4, 0], [0, 1.7]].map(([x, y]): Point => [eyeX - 5 + (x ?? 0), eyeY + 6.4 + (y ?? 0)])) },
    ...(isAwake ? [circle(eyeX, eyeY, 2.5, DARK), circle(eyeX + 0.8, eyeY - 0.9, 0.8, '#FFFFFF')] : pen([[eyeX - 2.8, eyeY], [eyeX, eyeY + 1.4], [eyeX + 2.8, eyeY]], 1.2, DARK)),
    ...(m.asks
      ? [...pen([[-6.5, 6], [-5.5, 1.8], [-2, -0.8], [2.2, -0.6], [5.4, 2], [5.8, 6], [3.2, 9.4], [0.4, 12], [0, 15.6]].map(([x, y]): Point => [105 + (x ?? 0), signY + (y ?? 0)]), 3.8, '#FACC15'), circle(105, signY + 22.5, 2.5, '#FACC15')]
      : m.isWorking
        // Bubbles rise behind the head and burst.
        ? [0, 1, 2].map(i => {
          const k = (phase / (2 * Math.PI) + i / 3) % 1
          return circle(112 - i * 9 + Math.sin(k * 6 + i) * 2, 40 - k * 34, k > 0.94 ? 0.01 : 1.4 + k * 2.2, '#7CC5EA')
        })
        : [0, 1].flatMap(i => {
          const k = (phase / (2 * Math.PI) + i / 2) % 1
          const s = 2.4 + k * 2.6
          return k > 0.92 ? [] : pen([[-s, -s], [s, -s], [-s, s], [s, s]].map(([x, y]): Point => [108 + k * 9 + (x ?? 0), 38 - k * 27 + (y ?? 0)]), 1.5, '#9AA7B0')
        })),
  ]
}
