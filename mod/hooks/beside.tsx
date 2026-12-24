import type { ClientModule } from 'claude-code'

import { boxes, HIGH, picture, WIDE } from './picture'

// The mascot and a few short lines in the free space beside the message box.
export type Part = { text: string; color: string }
type Props = { lines: Part[][]; isWorking: boolean; asks: boolean; hasBoard: boolean; isTerminal: boolean }

const Beside: ClientModule<Props, { tick: number }> = (props, surface) => {
  const { Box, Text } = surface.elements
  if (surface.state === undefined) {
    let tick = 0
    surface.every(450, () => {
      tick += 1
      if (surface.isWindowFocused && !surface.isMotionReduced) surface.setState({ tick })
    })
    surface.setState({ tick })
  }
  // The board is the last line.
  surface.onPointer(e => {
    if (e.type === 'up' && props.hasBoard && e.x > WIDE && e.y === HIGH / 2 - 1) surface.post({ type: 'board' })
  })
  const grid = picture(props, surface.state?.tick ?? 0)
  const rows = HIGH / 2
  const mascot = props.isTerminal
    ? Array.from({ length: rows }, (_, y) => (
      <Box key={`r${y}`} flexDirection="row">
        {Array.from({ length: WIDE }, (_, x) => {
          const top = grid[y * 2]?.[x] ?? null
          const low = grid[y * 2 + 1]?.[x] ?? null
          return top === null && low === null
            ? <Text key={`c${x}`}> </Text>
            : <Text key={`c${x}`} color={top ?? low ?? undefined} backgroundColor={top !== null && low !== null ? low : undefined}>{top === null ? '▄' : '▀'}</Text>
        })}
      </Box>
    ))
    : boxes(grid).map(b => (
      <Box key={`${b.x}-${b.y}`} position="absolute" left={b.x} top={b.y / 2} width={b.w} height={0.5} backgroundColor={b.color} />
    ))
  return (
    <Box flexDirection="row" alignItems="flex-end">
      <Box key="mascot" width={WIDE} height={rows} flexDirection="column">{mascot}</Box>
      <Box key="lines" flexDirection="column" marginLeft={1}>
        {props.lines.map((line, i) => (
          <Box key={`l${i}`} flexDirection="row">{line.map((p, j) => <Text key={`p${j}`} color={p.color}>{p.text}</Text>)}</Box>
        ))}
      </Box>
    </Box>
  )
}

export default Beside
