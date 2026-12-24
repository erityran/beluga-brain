// What differs from one installation to the next. The mascot is in mascot.ts.
export const LANGUAGE: 'en' | 'tr' = 'en'

// Optional: a command whose last line is an HTML page to open, for example a cost board. Adds a button.
export const BOARD: string[] | null = null
// Optional: files that start like this mean that work runs outside this chat.
export const BUSY: { folder: string; prefix: string } | null = null
// Optional: what an earlier version kept for a chat.
export const earlier = async (_get: (key: string) => Promise<unknown>, _id: string): Promise<object | undefined> => undefined
