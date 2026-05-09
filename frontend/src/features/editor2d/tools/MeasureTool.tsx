import { useState, useCallback } from 'react'
import type React from 'react'
import { canvasToCm } from '@/lib/geometry'

export interface MeasureLine {
  id: string
  start: [number, number]
  end: [number, number]
}

interface MeasureToolResult {
  lines: MeasureLine[]
  pendingStart: [number, number] | null
  cursorPos: [number, number] | null
  onSvgClick: (e: React.MouseEvent<SVGSVGElement>, svgRef: React.RefObject<SVGSVGElement>) => void
  onSvgMouseMove: (e: React.MouseEvent<SVGSVGElement>, svgRef: React.RefObject<SVGSVGElement>) => void
  resetPending: () => void
  removeLine: (id: string) => void
  clearAll: () => void
}

let _idCounter = 0

export function useMeasureTool(zoom: number, pan: [number, number]): MeasureToolResult {
  const [lines, setLines] = useState<MeasureLine[]>([])
  const [pendingStart, setPendingStart] = useState<[number, number] | null>(null)
  const [cursorPos, setCursorPos] = useState<[number, number] | null>(null)

  const getPos = useCallback(
    (e: React.MouseEvent, svgRef: React.RefObject<SVGSVGElement>): [number, number] => {
      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect) return [0, 0]
      return canvasToCm([e.clientX - rect.left, e.clientY - rect.top], zoom, pan)
    },
    [zoom, pan],
  )

  const onSvgClick = useCallback(
    (e: React.MouseEvent<SVGSVGElement>, svgRef: React.RefObject<SVGSVGElement>) => {
      const pos = getPos(e, svgRef)
      if (!pendingStart) {
        setPendingStart(pos)
      } else {
        setLines((prev) => [
          ...prev,
          { id: String(++_idCounter), start: pendingStart, end: pos },
        ])
        setPendingStart(null)
        setCursorPos(null)
      }
    },
    [pendingStart, getPos],
  )

  const onSvgMouseMove = useCallback(
    (e: React.MouseEvent<SVGSVGElement>, svgRef: React.RefObject<SVGSVGElement>) => {
      setCursorPos(getPos(e, svgRef))
    },
    [getPos],
  )

  const resetPending = useCallback(() => {
    setPendingStart(null)
    setCursorPos(null)
  }, [])

  const clearAll = useCallback(() => {
    setLines([])
    setPendingStart(null)
    setCursorPos(null)
  }, [])

  const removeLine = useCallback((id: string) => {
    setLines((prev) => prev.filter((l) => l.id !== id))
  }, [])

  return { lines, pendingStart, cursorPos, onSvgClick, onSvgMouseMove, resetPending, removeLine, clearAll }
}
