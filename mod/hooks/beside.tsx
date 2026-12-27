import type { ClientModule } from 'claude-code'

import { roundOf, TRICK, trickAt } from './mascot'
import { halves, HIGH, strips, WIDE } from './picture'

// The mascot and a few short lines in the free space beside the message box.
export type Part = { text: string; color: string }
type Props = { lines: Part[][]; isWorking: boolean; asks: boolean; hasBoard: boolean; isTerminal: boolean }

const FRAME = 0.12
// What the clock needs of the last drawing.
let mood = { pace: 1, step: 0.1, rounds: 0 }

const Beside: ClientModule<Props, { rounds: number }> = (props, surface) => {
  const { Box, Text } = surface.elements
  if (surface.state === undefined) surface.setState({ rounds: 0 })
  // The next picture follows the one on screen: asleep it breathes slowly and is drawn less often.
  const rounds = surface.state?.rounds ?? 0
  const phase = (rounds % 1) * 2 * Math.PI
  const trick = trickAt(props, rounds)
  const pace = props.isWorking || props.asks ? 1 : 3
  mood = { pace, step: (FRAME * pace) / roundOf(props), rounds }
  if (surface.state === undefined) {
    let n = 0
    surface.every(FRAME * 1000, () => {
      n += 1
      if (n % mood.pace === 0 && surface.isWindowFocused && !surface.isMotionReduced) surface.setState({ rounds: (mood.rounds + mood.step) % TRICK.every })
    })
  }
  // The board is the last line.
  surface.onPointer(e => {
    if (e.type === 'up' && props.hasBoard && e.x > WIDE && e.y === HIGH - 1) surface.post({ type: 'board' })
  })
  const mascot = props.isTerminal
    ? halves(props, phase, trick).reduce<(string | null)[][][]>((rows, row, i) => {
      if (i % 2 === 0) rows.push([row])
      else rows[rows.length - 1]?.push(row)
      return rows
    }, []).map(([top = [], low = []], y) => (
      <Box key={`r${y}`} flexDirection="row">
        {top.map((a, x) => {
          const b = low[x] ?? null
          return a === null && b === null
            ? <Text key={`c${x}`}> </Text>
            : <Text key={`c${x}`} color={a ?? b ?? undefined} backgroundColor={a !== null && b !== null ? b : undefined}>{a === null ? '▄' : '▀'}</Text>
        })}
      </Box>
    ))
    : strips(props, phase, trick).map((s, i) => (
      <Box key={`s${i}`} position="absolute" left={s.left} top={s.top} width={s.width} height={s.height} backgroundColor={s.color} />
    ))
  return (
    <Box flexDirection="row" alignItems="flex-end">
      <Box key="mascot" width={WIDE} height={HIGH} flexDirection="column">{mascot}</Box>
      <Box key="lines" flexDirection="column" marginLeft={1}>
        {props.lines.map((line, i) => (
          <Box key={`l${i}`} flexDirection="row">{line.map((p, j) => <Text key={`p${j}`} color={p.color}>{p.text}</Text>)}</Box>
        ))}
      </Box>
    </Box>
  )
}

export default Beside
