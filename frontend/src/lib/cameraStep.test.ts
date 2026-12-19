import { expect, it } from 'vitest'
import { cameraStep } from './cameraStep'
it('projects forward, strafes and normalizes boosted diagonals', () => {
  expect(cameraStep(new Set(['ArrowUp']), [0, -0.3], 0.1)[1]).toBeCloseTo(-0.3)
  expect(cameraStep(new Set(['KeyD']), [1, 0], 0.05)[1]).toBeCloseTo(0.15)
  expect(Math.hypot(...cameraStep(new Set(['ShiftLeft', 'KeyA', 'ArrowDown']), [1, 0], 0.1))).toBeCloseTo(0.6)
})
