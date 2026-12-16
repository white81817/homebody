import { api, ApiError, message } from './api'
import type { PlanV1 } from './plan/types.gen'

export type SaveState = { status: 'saved' | 'pending' | 'saving' | 'failed' | 'conflict'; error?: string }

// Only one PUT can hold the current version. Edits during a PUT replace the
// waiting snapshot. A rejected PUT never advances the version.
export class Autosave {
  private pending?: PlanV1
  private busy = false
  private timer?: ReturnType<typeof setTimeout>
  private paused?: SaveState
  constructor(
    private version: number,
    private notify: (state: SaveState) => void,
  ) {}
  get savedVersion() {
    return this.version
  }
  get dirty() {
    return !!this.pending || this.busy
  }
  queue(plan: PlanV1) {
    this.pending = plan
    if (this.paused?.status === 'conflict') return
    this.paused = undefined
    this.notify({ status: 'pending' })
    clearTimeout(this.timer)
    this.timer = setTimeout(() => this.flush(), 900)
  }
  async flush() {
    clearTimeout(this.timer)
    if (this.busy || this.paused?.status === 'conflict') return
    this.paused = undefined
    this.busy = true
    try {
      while (this.pending) {
        const plan: PlanV1 = this.pending
        this.pending = undefined
        this.notify({ status: 'saving' })
        try {
          this.version = (await api.save(plan, this.version)).version
        } catch (e) {
          clearTimeout(this.timer)
          this.pending ??= plan
          this.paused = {
            status: e instanceof ApiError && e.status === 409 ? 'conflict' : 'failed',
            error: message(e),
          }
          this.notify(this.paused)
          return
        }
      }
      this.notify({ status: 'saved' })
    } finally {
      this.busy = false
    }
  }
}
