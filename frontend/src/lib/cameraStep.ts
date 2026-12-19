import type { P } from './plan/geom'

// Horizontal translation in metres, with a bounded step after suspended frames.
export function cameraStep(keys: ReadonlySet<string>, [x, z]: P, dt: number): P {
  const down = (a: string, b: string) => Number(keys.has(a) || keys.has(b))
  const f = down('KeyW', 'ArrowUp') - down('KeyS', 'ArrowDown')
  const r = down('KeyD', 'ArrowRight') - down('KeyA', 'ArrowLeft')
  const length = Math.hypot(x, z) * Math.hypot(f, r)
  if (!length) return [0, 0]
  const step = ((down('ShiftLeft', 'ShiftRight') ? 6 : 3) * Math.min(dt, 0.1)) / length
  return [(x * f - z * r) * step, (z * f + x * r) * step]
}
