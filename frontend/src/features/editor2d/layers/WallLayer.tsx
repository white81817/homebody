import React, { memo, useCallback } from 'react'
import type { Wall, Opening } from '@/types/floorplan'
import type { WallQuad } from '@/lib/geometry'
import { wallLength, wallDirection } from '@/lib/geometry'

const DEFAULT_HALF_WIDTHS: Record<Opening['type'], number> = {
  door: 45,
  window: 60,
  archway: 75,
}

interface WallLayerProps {
  walls: Wall[]
  openings: Opening[]
  wallQuads: Map<string, WallQuad>
  selectedIds: string[]
  hoveredId: string | null
  zoom: number
  onWallClick: (id: string, e: React.MouseEvent) => void
  onWallMouseEnter: (id: string) => void
  onWallMouseLeave: () => void
  onWallMouseMove?: (id: string, e: React.MouseEvent) => void
  showOpeningPreview?: boolean
  previewWallId?: string | null
  previewPosition?: number | null
  openingToolType?: 'door' | 'window' | 'archway' | null
  onOpeningClick?: (id: string, e: React.MouseEvent) => void
}

function openingColor(type: Opening['type']): string {
  switch (type) {
    case 'door': return '#F97316'
    case 'window': return '#3B82F6'
    case 'archway': return '#8B5CF6'
  }
}

const WallLayer = memo(function WallLayer({
  walls,
  openings,
  wallQuads,
  selectedIds,
  hoveredId,
  zoom,
  onWallClick,
  onWallMouseEnter,
  onWallMouseLeave,
  onWallMouseMove,
  showOpeningPreview,
  previewWallId,
  previewPosition,
  openingToolType,
  onOpeningClick,
}: WallLayerProps) {
  const strokeWidth = Math.max(0.5, 1 / zoom)

  const handleWallClick = useCallback(
    (id: string, e: React.MouseEvent) => {
      e.stopPropagation()
      onWallClick(id, e)
    },
    [onWallClick],
  )

  return (
    <g data-layer="walls">
      {walls.map((wall) => {
        const quad = wallQuads.get(wall.id)
        if (!quad) return null

        const isSelected = selectedIds.includes(wall.id)
        const isHovered = hoveredId === wall.id

        const [p0, p1, p2, p3] = quad.corners
        const pts = [p0, p1, p2, p3].map((p) => `${p[0]},${p[1]}`).join(' ')

        const wallOpenings = openings.filter((o) => o.wallId === wall.id)
        const len = wallLength(wall)
        const dir = wallDirection(wall)
        const norm = [-dir[1], dir[0]] as [number, number]

        return (
          <g key={wall.id}>
            {/* Wall polygon */}
            <polygon
              points={pts}
              fill={isSelected ? '#DBEAFE' : isHovered ? '#F1F5F9' : '#D1D5DB'}
              stroke={isSelected ? '#3B82F6' : isHovered ? '#94A3B8' : '#6B7280'}
              strokeWidth={isSelected ? 2 / zoom : strokeWidth}
              strokeLinejoin="round"
              cursor="pointer"
              onClick={(e) => handleWallClick(wall.id, e)}
              onMouseEnter={() => onWallMouseEnter(wall.id)}
              onMouseLeave={onWallMouseLeave}
              onMouseMove={onWallMouseMove ? (e) => onWallMouseMove(wall.id, e) : undefined}
            />

            {/* Openings */}
            {wallOpenings.map((opening) => {
              const cx = wall.start[0] + dir[0] * len * opening.position
              const cy = wall.start[1] + dir[1] * len * opening.position
              const hw = opening.width / 2
              const ht = wall.thickness / 2
              const isOpeningSelected = selectedIds.includes(opening.id)
              const color = openingColor(opening.type)

              // Cutout corners
              const ox0 = cx - dir[0] * hw + norm[0] * ht
              const oy0 = cy - dir[1] * hw + norm[1] * ht
              const ox1 = cx + dir[0] * hw + norm[0] * ht
              const oy1 = cy + dir[1] * hw + norm[1] * ht
              const ox2 = cx + dir[0] * hw - norm[0] * ht
              const oy2 = cy + dir[1] * hw - norm[1] * ht
              const ox3 = cx - dir[0] * hw - norm[0] * ht
              const oy3 = cy - dir[1] * hw - norm[1] * ht

              const oPts = `${ox0},${oy0} ${ox1},${oy1} ${ox2},${oy2} ${ox3},${oy3}`

              // Door: hinge at the start side of cutout (inner face)
              const hingeX = cx - dir[0] * hw
              const hingeY = cy - dir[1] * hw
              // Door leaf opens perpendicular (into norm direction)
              const leafTipX = hingeX + norm[0] * opening.width
              const leafTipY = hingeY + norm[1] * opening.width
              // Arc endpoint = other edge of door opening
              const arcEndX = cx + dir[0] * hw
              const arcEndY = cy + dir[1] * hw

              return (
                <g
                  key={opening.id}
                  style={{ cursor: onOpeningClick ? 'pointer' : 'default' }}
                  onClick={onOpeningClick ? (e) => { e.stopPropagation(); onOpeningClick(opening.id, e) } : undefined}
                >
                  {/* White cutout */}
                  <polygon
                    points={oPts}
                    fill="white"
                    stroke={isOpeningSelected ? '#6366F1' : color}
                    strokeWidth={(isOpeningSelected ? 2 : 1.5) / zoom}
                  />

                  {/* Door symbol */}
                  {opening.type === 'door' && (
                    <>
                      {/* Door leaf */}
                      <line
                        x1={hingeX} y1={hingeY}
                        x2={leafTipX} y2={leafTipY}
                        stroke={color} strokeWidth={1.5 / zoom}
                      />
                      {/* Swing arc from leaf tip to arc end */}
                      <path
                        d={`M ${leafTipX},${leafTipY} A ${opening.width},${opening.width} 0 0,0 ${arcEndX},${arcEndY}`}
                        fill="none"
                        stroke={color}
                        strokeWidth={0.8 / zoom}
                        strokeDasharray={`${3 / zoom},${2 / zoom}`}
                      />
                    </>
                  )}

                  {/* Window symbol */}
                  {opening.type === 'window' && (
                    <>
                      {/* Two outer sill lines */}
                      <line x1={ox0} y1={oy0} x2={ox3} y2={oy3} stroke={color} strokeWidth={1 / zoom} />
                      <line x1={ox1} y1={oy1} x2={ox2} y2={oy2} stroke={color} strokeWidth={1 / zoom} />
                      {/* Inner glass line */}
                      <line
                        x1={(ox0 + ox1) / 2} y1={(oy0 + oy1) / 2}
                        x2={(ox3 + ox2) / 2} y2={(oy3 + oy2) / 2}
                        stroke={color} strokeWidth={0.6 / zoom} opacity={0.5}
                      />
                    </>
                  )}

                  {/* Archway: thick arc */}
                  {opening.type === 'archway' && (
                    <path
                      d={`M ${ox0},${oy0} L ${ox3},${oy3} M ${ox1},${oy1} L ${ox2},${oy2}`}
                      stroke={color} strokeWidth={1.5 / zoom}
                    />
                  )}

                  {/* Selection highlight ring */}
                  {isOpeningSelected && (
                    <polygon
                      points={oPts}
                      fill="none"
                      stroke="#6366F1"
                      strokeWidth={3 / zoom}
                      opacity={0.5}
                    />
                  )}
                </g>
              )
            })}

            {/* Opening preview while using opening tool */}
            {showOpeningPreview && previewWallId === wall.id && previewPosition != null && openingToolType && (
              (() => {
                const pCx = wall.start[0] + dir[0] * len * previewPosition
                const pCy = wall.start[1] + dir[1] * len * previewPosition
                const hw = DEFAULT_HALF_WIDTHS[openingToolType]
                const ht2 = wall.thickness / 2
                const previewPts = [
                  `${pCx - dir[0] * hw + norm[0] * ht2},${pCy - dir[1] * hw + norm[1] * ht2}`,
                  `${pCx + dir[0] * hw + norm[0] * ht2},${pCy + dir[1] * hw + norm[1] * ht2}`,
                  `${pCx + dir[0] * hw - norm[0] * ht2},${pCy + dir[1] * hw - norm[1] * ht2}`,
                  `${pCx - dir[0] * hw - norm[0] * ht2},${pCy - dir[1] * hw - norm[1] * ht2}`,
                ].join(' ')
                return (
                  <polygon
                    points={previewPts}
                    fill="rgba(59,130,246,0.25)"
                    stroke="#3B82F6"
                    strokeWidth={2 / zoom}
                    strokeDasharray={`${4 / zoom},${3 / zoom}`}
                    style={{ pointerEvents: 'none' }}
                  />
                )
              })()
            )}
          </g>
        )
      })}
    </g>
  )
})

export default WallLayer
