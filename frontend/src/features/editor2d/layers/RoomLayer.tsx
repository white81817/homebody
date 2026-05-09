import React, { memo } from 'react'
import type { Room } from '@/types/floorplan'

interface RoomLayerProps {
  rooms: Room[]
  zoom: number
}

// Cycle through soft fill colours for room backgrounds
const ROOM_FILLS = [
  'rgba(219,234,254,0.45)',
  'rgba(220,252,231,0.45)',
  'rgba(254,243,199,0.45)',
  'rgba(252,231,243,0.45)',
  'rgba(237,233,254,0.45)',
  'rgba(255,237,213,0.45)',
]

/**
 * RoomLayer – fills detected room polygons with a translucent colour
 * and labels them with their name.
 * Receives rooms as a prop (parent computes via useRoomDetect) to avoid
 * re-running room detection on every render.
 */
const RoomLayer = memo(function RoomLayer({ rooms, zoom }: RoomLayerProps) {
  return (
    <g data-layer="rooms" style={{ pointerEvents: 'none' }}>
      {rooms.map((room, i) => {
        if (!room.polygon || room.polygon.length < 3) return null

        const fill = ROOM_FILLS[i % ROOM_FILLS.length]
        const points = room.polygon.map((p) => `${p[0]},${p[1]}`).join(' ')

        // Centroid for label
        const cx = room.polygon.reduce((s, p) => s + p[0], 0) / room.polygon.length
        const cy = room.polygon.reduce((s, p) => s + p[1], 0) / room.polygon.length

        // Area in m²
        const areaSqm = room.area ? (room.area / 10000).toFixed(1) : null

        const fontSize = Math.max(8, Math.min(18, 13 / zoom))

        return (
          <g key={room.id}>
            <polygon
              points={points}
              fill={fill}
              stroke="none"
            />
            <text
              x={cx}
              y={cy - (areaSqm ? fontSize * 0.7 : 0)}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={fontSize}
              fill="#475569"
              fontFamily="system-ui, sans-serif"
              fontWeight="500"
              style={{ userSelect: 'none' }}
            >
              {room.name}
            </text>
            {areaSqm && (
              <text
                x={cx}
                y={cy + fontSize * 0.8}
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize={fontSize * 0.8}
                fill="#94A3B8"
                fontFamily="system-ui, sans-serif"
                style={{ userSelect: 'none' }}
              >
                {areaSqm} m²
              </text>
            )}
          </g>
        )
      })}
    </g>
  )
})

export default RoomLayer
