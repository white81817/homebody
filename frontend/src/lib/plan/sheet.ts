export type Stop = 'peek' | 'half' | 'full'
export function snapSheet(stop: Stop, delta: number): Stop {
  if (Math.abs(delta) < 6) return stop === 'peek' ? 'half' : 'peek'
  if (delta > 0) return stop === 'full' && delta < 240 ? 'half' : 'peek'
  return stop === 'peek' && delta > -240 ? 'half' : 'full'
}
