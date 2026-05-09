import { useCallback } from 'react'
import type { Wall } from '@/types/floorplan'
import { snapToGrid, snapToEndpoint } from '@/lib/geometry'

/**
 * useSnap – returns a memoized snapPoint function.
 * Snaps to grid first; then if any wall endpoint is within
 * (15 / zoom) cm it snaps to that endpoint instead.
 */
export function useSnap(walls: Wall[], gridSize: number, zoom: number) {
  const snapPoint = useCallback(
    (raw: [number, number]): [number, number] => {
      // Snap threshold in cm: 15px on screen converted to cm
      const thresholdCm = 15 / zoom
      const gridSnapped = snapToGrid(raw, gridSize)
      const endpointSnap = snapToEndpoint(gridSnapped, walls, thresholdCm)
      return endpointSnap ?? gridSnapped
    },
    [walls, gridSize, zoom],
  )

  return { snapPoint }
}
