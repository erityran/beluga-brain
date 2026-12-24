// What differs from one installation to the next. The row itself is in register.tsx.
export const LANGUAGE: 'en' | 'tr' = 'en'

// Optional: a command whose last line is an HTML page to open, for example a cost board. Adds a button.
export const BOARD: string[] | null = null
// Optional: files that start like this mean that work runs outside this chat.
export const BUSY: { folder: string; prefix: string } | null = null

// Optional: what an earlier version of the row kept for a chat.
export const earlier = async (_get: (key: string) => Promise<unknown>, _id: string): Promise<object | undefined> => undefined

// The little brain, drawn in units of one pixel; the eyes, the arms and the computer are added by the row.
export const COLOR = '#E58FB1'
const FOLD = '#C46A90'
export const BODY =
  `<rect x="8" y="10" width="3" height="2" fill="${COLOR}"/><rect x="13" y="10" width="3" height="2" fill="${COLOR}"/>` +
  `<rect x="7" y="11" width="10" height="1" fill="${COLOR}"/><rect x="6" y="12" width="12" height="5" fill="${COLOR}"/>` +
  `<rect x="11.5" y="10.5" width="1" height="2" fill="${FOLD}"/><rect x="8" y="11.4" width="1.6" height="0.6" fill="${FOLD}"/>` +
  `<rect x="14.4" y="11.4" width="1.6" height="0.6" fill="${FOLD}"/><rect x="11.5" y="15.6" width="1" height="1.4" fill="${FOLD}"/>`
