import { rmSync } from 'node:fs'
import { tmpdir } from 'node:os'

export default function teardown() {
  const dir = process.env.HOMEBODY_E2E_DATA
  if (dir && dir.startsWith(tmpdir())) rmSync(dir, { recursive: true, force: true })
}
