import React, { memo } from 'react'
import type { MeasureLine } from '../tools/MeasureTool'

interface MeasureLayerProps {
  lines: MeasureLine[]
  pendingStart: [number, number] | null
  cursorPos: [number, number] | null
  zoom: number
  onRemoveLine?: (id: string) => void
}

function dist(a: [number, number], b: [number, number]): number {
  return Math.sqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)
}

function formatLen(cm: number): string {
  if (cm >= 100) return `${(cm / 100).toFixed(2)} m`
  return `${Math.round(cm)} cm`
}

const MeasureLayer = memo(function MeasureLayer({
  lines,
  pendingStart,
  cursorPos,
  zoom,
  onRemoveLine,
}: MeasureLayerProps) {
  const sw = 1.5 / zoom
  const fontSize = Math.max(8, Math.min(14, 12 / zoom))
  const tickH = 6 / zoom
  const arrowSize = 6 / zoom

  function renderLine(
    id: string,
    start: [number, number],
    end: [number, number],
    isDraft: boolean,
  ) {
    const length = dist(start, end)
    if (length < 1) return null
    const dx = end[0] - start[0]
    const dy = end[1] - start[1]
    const mx = (start[0] + end[0]) / 2
    const my = (start[1] + end[1]) / 2
    const angle = (Math.atan2(dy, dx) * 180) / Math.PI
    const normalAngle = angle - 90
    const nx = Math.cos((normalAngle * Math.PI) / 180)
    const ny = Math.sin((normalAngle * Math.PI) / 180)
    const offset = 14 / zoom
    const lx = mx + nx * offset
    const ly = my + ny * offset
    const label = formatLen(length)
    const color = isDraft ? '#3B82F6' : '#F59E0B'

    return (
      <g key={id} style={{ pointerEvents: 'none' }}>
        {/* Main line */}
        <line
          x1={start[0]} y1={start[1]}
          x2={end[0]} y2={end[1]}
          stroke={color}
          strokeWidth={sw}
          strokeDasharray={isDraft ? `${4 / zoom},${3 / zoom}` : undefined}
        />
        {/* End ticks */}
        {[start, end].map((pt, i) => {
          const ux = -dy / length
          const uy = dx / length
          return (
            <line
              key={i}
              x1={pt[0] + ux * tickH} y1={pt[1] + uy * tickH}
              x2={pt[0] - ux * tickH} y2={pt[1] - uy * tickH}
              stroke={color}
              strokeWidth={sw}
            />
          )
        })}
        {/* Label */}
        <g transform={`translate(${lx},${ly}) rotate(${angle > 90 || angle < -90 ? angle + 180 : angle})`}>
          <rect
            x={-label.length * fontSize * 0.31 - 3 / zoom}
            y={-fontSize * 0.7 - 2 / zoom}
            width={label.length * fontSize * 0.62 + 6 / zoom}
            height={fontSize + 4 / zoom}
            rx={3 / zoom}
            fill="white"
            stroke={color}
            strokeWidth={sw * 0.7}
            opacity={0.92}
          />
          <text
            textAnchor="middle"
            dominantBaseline="middle"
            fontSize={fontSize}
            fill={color}
            fontFamily="system-ui, monospace, sans-serif"
            fontWeight="600"
          >
            {label}
          </text>
        </g>
        {/* Start/end dots */}
        <circle cx={start[0]} cy={start[1]} r={3 / zoom} fill={color} />
        <circle cx={end[0]} cy={end[1]} r={3 / zoom} fill={color} />

        {/* Delete button (only for committed lines) */}
        {!isDraft && onRemoveLine && (() => {
          const btnR = 6 / zoom
          const btnX = lx + nx * (fontSize * 0.7 + btnR + 2 / zoom)
          const btnY = ly + ny * (fontSize * 0.7 + btnR + 2 / zoom)
          return (
            <g
              transform={`translate(${mx},${my})`}
              style={{ cursor: 'pointer', pointerEvents: 'all' }}
              onClick={(e) => { e.stopPropagation(); onRemoveLine(id) }}
            >
              <circle
                cx={0} cy={-(fontSize * 0.9 + btnR) / zoom * zoom}
                r={btnR}
                fill="#EF4444"
                opacity={0.85}
              />
              <text
                x={0}
                y={-(fontSize * 0.9 + btnR) / zoom * zoom}
                textAnchor="middle"
                dominantBaseline="middle"
                fontSize={fontSize * 0.9}
                fill="white"
                fontWeight="bold"
                style={{ userSelect: 'none', pointerEvents: 'none' }}
              >
                ×
              </text>
            </g>
          )
        })()}
      </g>
    )
  }

  return (
    <g data-layer="measure">
      {lines.map((l) => renderLine(l.id, l.start, l.end, false))}
      {pendingStart && cursorPos && renderLine('draft', pendingStart, cursorPos, true)}
      {pendingStart && (
        <circle cx={pendingStart[0]} cy={pendingStart[1]} r={4 / zoom} fill="#3B82F6" opacity={0.8} />
      )}
    </g>
  )
})

export default MeasureLayer
