import type { P } from './geom'

type Pair = [P, P]
type Box = { x: number; y: number; w: number; h: number }
const distance = ([a, b]: Pair) => Math.hypot(a[0] - b[0], a[1] - b[1])
// Client coordinates relative to the SVG center. SVG uses xMidYMid meet.
export function pinchStep(prev: Pair, next: Pair, box: Box, width: number, height: number) {
  const before = distance(prev),
    after = distance(next)
  if (!before || !after || !width || !height) return box
  const unit = Math.max(box.w, box.h) / 820
  const k = Math.min(600 / unit, Math.max(0.35 / unit, before / after))
  const scale = Math.max(box.w / width, box.h / height)
  const shift = (i: 0 | 1) => (scale * (prev[0][i] + prev[1][i] - k * (next[0][i] + next[1][i]))) / 2
  return {
    x: box.x + (box.w * (1 - k)) / 2 + shift(0),
    y: box.y + (box.h * (1 - k)) / 2 + shift(1),
    w: box.w * k,
    h: box.h * k,
  }
}
