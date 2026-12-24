import { MASCOT } from './own'

// The mascot in this moment, as rows of colors: 18 wide, 12 high, null for nothing.
export type Mood = { isWorking: boolean; asks: boolean }
export const WIDE = 18
export const HIGH = 12

const QUESTION = ['###', '..#', '.#.', '...', '.#.']
const SLEEP = ['###', '..#', '.#.', '###']

export const picture = ({ isWorking, asks }: Mood, tick: number) => {
  const grid: (string | null)[][] = Array.from({ length: HIGH }, () => Array.from({ length: WIDE }, () => null))
  const put = (rows: readonly string[], left: number, top: number, color: (c: string) => string | null) =>
    rows.forEach((row, y) => [...row].forEach((c, x) => {
      const line = grid[top + y]
      if (c !== '.' && line && left + x < WIDE) line[left + x] = color(c)
    }))
  const isAwake = isWorking || asks
  const body = MASCOT.pictures[isWorking ? tick % MASCOT.pictures.length : 0] ?? []
  put(body, 0, HIGH - body.length, c => MASCOT.colors[c === 'k' && !isAwake ? MASCOT.skin : c] ?? null)
  // Only the mark over the head moves while it waits, so it is seen without being a nuisance.
  if (asks) put(QUESTION, MASCOT.sign, 0, () => '#FACC15')
  else if (isWorking) put(['#.#.#'.slice(0, (tick % 3) * 2 + 1)], MASCOT.sign - 1, 3, () => '#8FD18F')
  else if (tick % 4 < 2) put(SLEEP, MASCOT.sign, tick % 2, () => '#9AA0A6')
  return grid
}

// Neighbours of one color as one box, so few boxes are drawn.
export const boxes = (grid: (string | null)[][]) => grid.flatMap((row, y) => {
  const out: { x: number; y: number; w: number; color: string }[] = []
  row.forEach((color, x) => {
    const last = out[out.length - 1]
    if (color === null) return
    if (last && last.color === color && last.x + last.w === x) last.w += 1
    else out.push({ x, y, w: 1, color })
  })
  return out
})

// For places that draw no moving parts of our own: the same pictures as one animated image.
export const svg = (mood: Mood) => {
  const frames = 6
  const body = Array.from({ length: frames }, (_, i) => `<g opacity="${i === 0 ? 1 : 0}">` +
    boxes(picture(mood, i)).map(b => `<rect x="${b.x}" y="${b.y}" width="${b.w}" height="1" fill="${b.color}"/>`).join('') +
    `<animate attributeName="opacity" calcMode="discrete" values="${Array.from({ length: frames }, (_, j) => (i === j ? 1 : 0)).join(';')}" dur="${frames * 0.45}s" repeatCount="indefinite"/></g>`).join('')
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDE} ${HIGH}" width="${WIDE * 3}" height="${HIGH * 3}" shape-rendering="crispEdges">${body}</svg>`
}
