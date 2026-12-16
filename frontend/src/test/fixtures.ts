import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { PlanV1 } from '../lib/plan/types.gen'

/** Shared golden fixtures live in backend/fixtures (hand-specified, not produced by either engine). */
export function loadSamplePlan(): PlanV1 {
  const url = new URL('../../../backend/fixtures/sample_2r2l.expected.json', import.meta.url)
  return JSON.parse(readFileSync(fileURLToPath(url), 'utf8')) as PlanV1
}

/** Deterministic PRNG for shuffle tests. */
export function rng(seed: number): () => number {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 2 ** 32
  }
}
