import React, {
  useRef,
  useEffect,
  useCallback,
  useState,
  useMemo,
} from 'react'
import { useFloorPlanStore } from '@/store/floorplanStore'
import { useUIStore } from '@/store/uiStore'
import { useHistoryStore } from '@/store/historyStore'
import { computeMiterJoints } from '@/lib/geometry'

import GridLayer from './layers/GridLayer'
import RoomLayer from './layers/RoomLayer'
import WallLayer from './layers/WallLayer'
import MeasurementLayer from './layers/MeasurementLayer'
import FurnitureFootprintLayer, {
  type CatalogDimensions,
} from './layers/FurnitureFootprintLayer'
import DraftLayer from './layers/DraftLayer'

import MeasureLayer from './layers/MeasureLayer'
import WallHandleLayer from './layers/WallHandleLayer'
import BackgroundImageLayer from './layers/BackgroundImageLayer'
import { useRoomDetect } from './hooks/useRoomDetect'
import { useWallTool } from './tools/WallTool'
import { useSelectTool } from './tools/SelectTool'
import { useOpeningTool } from './tools/OpeningTool'
import { useMeasureTool } from './tools/MeasureTool'

interface Editor2DProps {
  /** Map from catalogId to furniture dimensions (width/depth/name) */
  catalogCache?: Map<string, CatalogDimensions>
}

export default function Editor2D({ catalogCache = new Map() }: Editor2DProps) {
  const svgRef = useRef<SVGSVGElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const [containerSize, setContainerSize] = useState({ w: 800, h: 600 })

  const { plan } = useFloorPlanStore()
  const {
    activeTool,
    zoom,
    pan,
    selectedIds,
    hoveredId,
    showMeasurements,
    showFurniture,
    backgroundImage,
    setZoom,
    setPan,
    clearSelection,
    setHovered,
    setTool,
  } = useUIStore()
  const { undo, redo, canUndo, canRedo } = useHistoryStore()
  const { deleteWall, deleteFurniture, rotateFurniture } = useFloorPlanStore()

  // Track container size with ResizeObserver
  useEffect(() => {
    const el = containerRef.current
    if (!el) return
    const ro = new ResizeObserver((entries) => {
      const e = entries[0]
      setContainerSize({ w: e.contentRect.width, h: e.contentRect.height })
    })
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Memoised wall quads (miter joints)
  const wallQuads = useMemo(
    () => computeMiterJoints(plan.walls),
    [plan.walls],
  )

  // Detected rooms
  const detectedRooms = useRoomDetect(plan.walls)

  // Tool hooks
  const wallTool = useWallTool(zoom, pan, svgRef as React.RefObject<SVGSVGElement>)
  const selectTool = useSelectTool(zoom, pan)
  const doorTool = useOpeningTool('door', zoom, pan)
  const windowTool = useOpeningTool('window', zoom, pan)
  const measureTool = useMeasureTool(zoom, pan)

  // Opening tool router
  const activeOpeningTool =
    activeTool === 'door' ? doorTool
    : activeTool === 'window' ? windowTool
    : null

  // Reset tool state when switching tools
  const prevTool = React.useRef(activeTool)
  useEffect(() => {
    if (prevTool.current !== activeTool) {
      wallTool.reset()
      measureTool.resetPending()
      prevTool.current = activeTool
    }
  }, [activeTool, wallTool.reset, measureTool.resetPending])

  // ── Wheel zoom ──────────────────────────────────────────────────────────────
  const handleWheel = useCallback(
    (e: WheelEvent) => {
      e.preventDefault()
      const rect = svgRef.current?.getBoundingClientRect()
      if (!rect) return

      const mouseX = e.clientX - rect.left
      const mouseY = e.clientY - rect.top

      const zoomFactor = e.deltaY < 0 ? 1.1 : 1 / 1.1
      const newZoom = Math.max(0.05, Math.min(20, zoom * zoomFactor))

      // Zoom towards mouse position
      const newPanX = mouseX - (mouseX - pan[0]) * (newZoom / zoom)
      const newPanY = mouseY - (mouseY - pan[1]) * (newZoom / zoom)

      setZoom(newZoom)
      setPan([newPanX, newPanY])
    },
    [zoom, pan, setZoom, setPan],
  )

  useEffect(() => {
    const el = svgRef.current
    if (!el) return
    el.addEventListener('wheel', handleWheel, { passive: false })
    return () => el.removeEventListener('wheel', handleWheel)
  }, [handleWheel])

  // ── Middle-mouse / space+drag pan ───────────────────────────────────────────
  const isPanning = useRef(false)
  const panStart = useRef<[number, number]>([0, 0])
  const panOrigin = useRef<[number, number]>([0, 0])
  const spaceDown = useRef(false)

  const handleMouseDown = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if (e.button === 1 || spaceDown.current) {
        e.preventDefault()
        isPanning.current = true
        panStart.current = [e.clientX, e.clientY]
        panOrigin.current = [...pan] as [number, number]
      }
    },
    [pan],
  )

  const handleMouseMove = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if (isPanning.current) {
        const dx = e.clientX - panStart.current[0]
        const dy = e.clientY - panStart.current[1]
        setPan([panOrigin.current[0] + dx, panOrigin.current[1] + dy])
      }
    },
    [setPan],
  )

  const handleMouseUp = useCallback((e: React.MouseEvent<SVGSVGElement>) => {
    if (e.button === 1 || isPanning.current) {
      isPanning.current = false
    }
  }, [])

  // ── Keyboard shortcuts ──────────────────────────────────────────────────────
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = (e.target as Element).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return

      if (e.code === 'Space') {
        spaceDown.current = true
        e.preventDefault()
      }

      if (e.key === 'Escape') {
        clearSelection()
        setTool('select')
      }

      if ((e.key === 'Delete' || e.key === 'Backspace') && selectedIds.length > 0) {
        e.preventDefault()
        selectedIds.forEach((id) => {
          if (plan.walls.find((w) => w.id === id)) deleteWall(id)
          else if (plan.furniture.find((f) => f.id === id)) deleteFurniture(id)
        })
        clearSelection()
      }

      if (e.ctrlKey || e.metaKey) {
        if (e.key === 'z' && canUndo) { e.preventDefault(); undo() }
        if ((e.key === 'y' || (e.key === 'z' && e.shiftKey)) && canRedo) {
          e.preventDefault(); redo()
        }
      }

      if (!e.ctrlKey && !e.metaKey && !e.altKey) {
        if (e.key === 'w' || e.key === 'W') setTool('wall')
        if (e.key === 's' || e.key === 'S') setTool('select')
        if (e.key === 'd' || e.key === 'D') setTool('door')
        if (e.key === 'n' || e.key === 'N') setTool('window')

        if ((e.key === 'r' || e.key === 'R') && selectedIds.length > 0) {
          selectedIds.forEach((id) => {
            const item = plan.furniture.find((f) => f.id === id)
            if (item) rotateFurniture(id, (item.rotation + 15) % 360)
          })
        }
      }
    }
    const onKeyUp = (e: KeyboardEvent) => {
      if (e.code === 'Space') spaceDown.current = false
    }

    window.addEventListener('keydown', onKeyDown)
    window.addEventListener('keyup', onKeyUp)
    return () => {
      window.removeEventListener('keydown', onKeyDown)
      window.removeEventListener('keyup', onKeyUp)
    }
  }, [
    selectedIds,
    plan.walls,
    plan.furniture,
    clearSelection,
    setTool,
    deleteWall,
    deleteFurniture,
    undo,
    redo,
    canUndo,
    canRedo,
    rotateFurniture,
  ])

  // ── SVG viewBox ─────────────────────────────────────────────────────────────
  const { w, h } = containerSize
  const vbX = -pan[0] / zoom
  const vbY = -pan[1] / zoom
  const vbW = w / zoom
  const vbH = h / zoom
  const viewBox = `${vbX} ${vbY} ${vbW} ${vbH}`

  // ── SVG-level click handler ─────────────────────────────────────────────────
  const handleSvgClick = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      if (isPanning.current) return
      if (activeTool === 'wall') {
        wallTool.onSvgClick(e)
      } else if (activeTool === 'select') {
        selectTool.onSvgClick(e)
      } else if (activeTool === 'measure') {
        measureTool.onSvgClick(e, svgRef as React.RefObject<SVGSVGElement>)
      }
    },
    [activeTool, wallTool, selectTool, measureTool, svgRef],
  )

  const handleSvgMouseMove = useCallback(
    (e: React.MouseEvent<SVGSVGElement>) => {
      handleMouseMove(e)
      if (activeTool === 'wall') wallTool.onSvgMouseMove(e)
      if (activeTool === 'measure') measureTool.onSvgMouseMove(e, svgRef as React.RefObject<SVGSVGElement>)
    },
    [activeTool, wallTool, measureTool, handleMouseMove, svgRef],
  )

  // ── Cursor ──────────────────────────────────────────────────────────────────
  const cursor =
    isPanning.current || spaceDown.current ? 'grabbing'
    : activeTool === 'wall' ? 'crosshair'
    : activeTool === 'door' || activeTool === 'window' ? 'cell'
    : activeTool === 'measure' ? 'crosshair'
    : 'default'

  return (
    <div ref={containerRef} className="relative w-full h-full overflow-hidden bg-slate-50 select-none">
      <svg
        ref={svgRef}
        width={w}
        height={h}
        viewBox={viewBox}
        style={{ display: 'block', cursor }}
        onMouseDown={handleMouseDown}
        onMouseMove={handleSvgMouseMove}
        onMouseUp={handleMouseUp}
        onClick={handleSvgClick}
        onMouseLeave={activeOpeningTool ? activeOpeningTool.onSvgMouseLeave : undefined}
      >
        {/* Background image (floor plan reference) */}
        {backgroundImage && <BackgroundImageLayer image={backgroundImage} />}

        {/* Grid */}
        <GridLayer
          gridSize={plan.meta.gridSize}
          zoom={zoom}
          pan={pan}
          viewWidth={w}
          viewHeight={h}
        />

        {/* Rooms */}
        <RoomLayer rooms={detectedRooms} zoom={zoom} />

        {/* Walls */}
        <WallLayer
          walls={plan.walls}
          openings={plan.openings}
          wallQuads={wallQuads}
          selectedIds={selectedIds}
          hoveredId={hoveredId}
          zoom={zoom}
          onWallClick={
            activeOpeningTool
              ? (wallId, e) => {
                  const fakeRef = { current: svgRef.current } as React.RefObject<SVGSVGElement>
                  activeOpeningTool.onWallClick(wallId, e, fakeRef)
                }
              : selectTool.onElementClick
          }
          onWallMouseEnter={(id) => setHovered(id)}
          onWallMouseLeave={() => setHovered(null)}
          onWallMouseMove={
            activeOpeningTool
              ? (wallId, e) => {
                  const fakeRef = { current: svgRef.current } as React.RefObject<SVGSVGElement>
                  activeOpeningTool.onWallMouseMove(wallId, e, fakeRef)
                }
              : undefined
          }
          showOpeningPreview={!!activeOpeningTool}
          previewWallId={activeOpeningTool?.hoveredWallId ?? null}
          previewPosition={activeOpeningTool?.previewPosition ?? null}
          openingToolType={activeTool === 'door' ? 'door' : activeTool === 'window' ? 'window' : null}
          onOpeningClick={activeTool === 'select' ? selectTool.onElementClick : undefined}
        />

        {/* Furniture footprints */}
        {showFurniture && (
          <FurnitureFootprintLayer
            furniture={plan.furniture}
            catalog={catalogCache}
            selectedIds={selectedIds}
            hoveredId={hoveredId}
            zoom={zoom}
            onItemClick={selectTool.onElementClick}
            onItemMouseEnter={(id) => setHovered(id)}
            onItemMouseLeave={() => setHovered(null)}
            onItemMouseDown={(id, e) =>
              selectTool.onFurnitureDragStart(
                id,
                e,
                svgRef as React.RefObject<SVGSVGElement>,
              )
            }
          />
        )}

        {/* Measurements */}
        <MeasurementLayer
          walls={plan.walls}
          zoom={zoom}
          showMeasurements={showMeasurements}
        />

        {/* Draft wall being drawn */}
        {activeTool === 'wall' && (
          <DraftLayer
            draftStart={wallTool.draftStart}
            draftEnd={wallTool.draftEnd}
            zoom={zoom}
          />
        )}

        {/* Wall endpoint handles (when select tool + wall selected) */}
        {activeTool === 'select' && (
          <WallHandleLayer
            walls={plan.walls}
            selectedIds={selectedIds}
            zoom={zoom}
            onEndpointDragStart={(wallId, ep, e) =>
              selectTool.onWallEndpointDragStart(
                wallId, ep, e, svgRef as React.RefObject<SVGSVGElement>,
              )
            }
          />
        )}

        {/* Measure lines */}
        <MeasureLayer
          lines={measureTool.lines}
          pendingStart={activeTool === 'measure' ? measureTool.pendingStart : null}
          cursorPos={activeTool === 'measure' ? measureTool.cursorPos : null}
          zoom={zoom}
          onRemoveLine={measureTool.removeLine}
        />
      </svg>

      {/* Measure hint + clear button */}
      {activeTool === 'measure' && (
        <div className="absolute top-3 left-1/2 -translate-x-1/2 flex items-center gap-2 bg-white/90 backdrop-blur-sm border border-amber-300 rounded-lg px-3 py-1.5 text-xs text-amber-700 shadow pointer-events-auto">
          {measureTool.pendingStart ? '再次點擊設定終點' : '點擊設定起點'}
          {measureTool.lines.length > 0 && (
            <button
              onClick={measureTool.clearAll}
              className="ml-1 px-2 py-0.5 rounded bg-amber-100 hover:bg-amber-200 text-amber-800 font-medium"
            >
              清除全部
            </button>
          )}
        </div>
      )}

      {/* Zoom indicator */}
      <div className="absolute bottom-4 right-4 bg-white/80 backdrop-blur-sm border border-slate-200 rounded-lg px-3 py-1.5 text-xs text-slate-500 font-mono shadow-sm pointer-events-none">
        {Math.round(zoom * 100)}%
      </div>

      {/* Compass / scale bar */}
      <div className="absolute bottom-4 left-4 flex items-center gap-2 pointer-events-none">
        <div className="bg-white/80 backdrop-blur-sm border border-slate-200 rounded-lg px-2 py-1.5 shadow-sm">
          <div className="flex items-center gap-1">
            <div
              style={{ width: `${Math.round(100 * zoom)}px`, maxWidth: 120, minWidth: 20 }}
              className="h-0.5 bg-slate-400"
            />
            <span className="text-[10px] text-slate-500 font-mono whitespace-nowrap">
              {zoom >= 1 ? '100 cm' : `${Math.round(100 / zoom)} cm`}
            </span>
          </div>
        </div>
      </div>
    </div>
  )
}
