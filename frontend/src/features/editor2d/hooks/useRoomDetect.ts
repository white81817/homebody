import { useMemo } from 'react'
import type { Wall, Room } from '@/types/floorplan'
import { detectRooms } from '@/lib/geometry'

/**
 * useRoomDetect – memoized room detection from wall geometry.
 * Only recalculates when the walls array reference changes.
 */
export function useRoomDetect(walls: Wall[]): Room[] {
  const rooms = useMemo(() => detectRooms(walls), [walls])
  return rooms
}
