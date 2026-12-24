export type Limit = { kind: string; percentUsed: number; resetsAt?: string }
export type Kept = { cacheAt: number | null; removed: number; compacts: number; asks: boolean }

declare module 'claude-code' {
  interface PluginState {
    'brainery-band': {
      limits: Limit[]; tokens: number; kept: Kept; status: 'busy' | 'waiting' | 'idle'; isExtraBusy: boolean; isBeside: boolean; tick: number
    }
  }
}
