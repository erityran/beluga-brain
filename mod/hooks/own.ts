// What differs from one installation to the next, the mascot included. The rest is in the other files.
export const LANGUAGE: 'en' | 'tr' = 'en'

// Optional: a command whose last line is an HTML page to open, for example a cost board. Adds a button.
export const BOARD: string[] | null = null
// Optional: files that start like this mean that work runs outside this chat.
export const BUSY: { folder: string; prefix: string } | null = null
// Optional: what an earlier version kept for a chat.
export const earlier = async (_get: (key: string) => Promise<unknown>, _id: string): Promise<object | undefined> => undefined

// The mascot: a dolphin. Draw your own here, one letter for one pixel, 18 wide and 7 high, a dot for nothing.
// K is the open eye. A lower-case k is the part of the eye that closes when it sleeps, so it takes the color of `skin`.
// `sign` is the column where the question mark, the dots and the z stand. The two pictures take turns while it works.
export const MASCOT = {
  colors: { B: '#5AA9D6', D: '#3E87B5', L: '#D6ECF7', K: '#1F1F1F', k: '#1F1F1F' } as Record<string, string>,
  skin: 'B',
  sign: 12,
  pictures: [
    [
      '......DD..........',
      '....BDDDBBBB......',
      'D..BBBBBBBBBBB....',
      'DDBBBBBBBBBkBBBB..',
      '.DDBBBLLLLLKLBBBB.',
      'DD...LDDLLLLL.....',
      'D......DD.........',
    ],
    [
      '......DD..........',
      '....BDDDBBBB......',
      '...BBBBBBBBBBB....',
      'DDBBBBBBBBBkBBBB..',
      'DDDBBBLLLLLKLBBBB.',
      '.D...LDLLLLLL.....',
      '......DD..........',
    ],
  ],
}
