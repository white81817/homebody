import React, { memo } from 'react'
import type { FurnitureItem } from '@/types/floorplan'

export interface CatalogDimensions {
  width: number   // cm
  depth: number   // cm
  name: string
  modelUrl?: string
}

interface FurnitureFootprintLayerProps {
  furniture: FurnitureItem[]
  catalog: Map<string, CatalogDimensions>
  selectedIds: string[]
  hoveredId: string | null
  zoom: number
  onItemClick: (id: string, e: React.MouseEvent) => void
  onItemMouseEnter: (id: string) => void
  onItemMouseLeave: () => void
  onItemMouseDown: (id: string, e: React.MouseEvent) => void
}

/**
 * FurnitureFootprintLayer – renders each furniture item as a labelled
 * rectangle in the 2D floor plan.
 */
const FurnitureFootprintLayer = memo(function FurnitureFootprintLayer({
  furniture,
  catalog,
  selectedIds,
  hoveredId,
  zoom,
  onItemClick,
  onItemMouseEnter,
  onItemMouseLeave,
  onItemMouseDown,
}: FurnitureFootprintLayerProps) {
  return (
    <g data-layer="furniture">
      {furniture.map((item) => {
        const dims = catalog.get(item.catalogId)
        const w = (dims?.width ?? 80) * item.scale[0]
        const d = (dims?.depth ?? 60) * item.scale[2]
        const name = dims?.name ?? '家具'

        const isSelected = selectedIds.includes(item.id)
        const isHovered = hoveredId === item.id
        const [px, py] = item.position
        const angleDeg = item.rotation

        const fontSize = Math.max(6, Math.min(12, 10 / zoom))
        const strokeW = isSelected ? 2 / zoom : 1 / zoom

        return (
          <g
            key={item.id}
            transform={`translate(${px}, ${py}) rotate(${angleDeg})`}
            style={{ cursor: item.locked ? 'default' : 'grab' }}
            onClick={(e) => { e.stopPropagation(); onItemClick(item.id, e) }}
            onMouseEnter={() => onItemMouseEnter(item.id)}
            onMouseLeave={onItemMouseLeave}
            onMouseDown={(e) => { if (!item.locked) onItemMouseDown(item.id, e) }}
          >
            {/* Shadow */}
            <rect
              x={-w / 2 + 2 / zoom}
              y={-d / 2 + 2 / zoom}
              width={w}
              height={d}
              rx={2 / zoom}
              fill="rgba(0,0,0,0.08)"
            />
            {/* Body */}
            <rect
              x={-w / 2}
              y={-d / 2}
              width={w}
              height={d}
              rx={2 / zoom}
              fill={isSelected ? '#DBEAFE' : isHovered ? '#F1F5F9' : '#F8FAFC'}
              stroke={isSelected ? '#3B82F6' : isHovered ? '#94A3B8' : '#9CA3AF'}
              strokeWidth={strokeW}
              strokeDasharray={item.locked ? `${3 / zoom},${2 / zoom}` : undefined}
            />
            {/* Direction indicator (front edge) */}
            <line
              x1={-w / 2 + 2 / zoom}
              y1={-d / 2}
              x2={w / 2 - 2 / zoom}
              y2={-d / 2}
              stroke={isSelected ? '#3B82F6' : '#94A3B8'}
              strokeWidth={2 / zoom}
            />
            {/* Label */}
            <text
              x={0}
              y={0}
              textAnchor="middle"
              dominantBaseline="middle"
              fontSize={fontSize}
              fill={isSelected ? '#1D4ED8' : '#374151'}
              fontFamily="system-ui, sans-serif"
              style={{ userSelect: 'none', pointerEvents: 'none' }}
            >
              {name}
            </text>
            {/* Lock icon */}
            {item.locked && (
              <text
                x={w / 2 - 4 / zoom}
                y={-d / 2 + 4 / zoom}
                fontSize={fontSize * 0.9}
                textAnchor="end"
                dominantBaseline="hanging"
                fill="#94A3B8"
                style={{ userSelect: 'none', pointerEvents: 'none' }}
              >
                🔒
              </text>
            )}
          </g>
        )
      })}
    </g>
  )
})

export default FurnitureFootprintLayer
