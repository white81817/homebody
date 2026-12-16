import { useEffect, useState } from 'react'
import { api } from './lib/api'
import type { FurnitureInstance, ParametricModel } from './lib/plan/types.gen'
type Primitive = ParametricModel['primitive']
type Triple = [number, number, number]

// Unit-sized local model. Back = -Z, feet = Y zero. Never load third-party assets.
function Parts({ kind }: { kind: Primitive }) {
  const wood = '#bf9064',
    pale = '#e4c9a4',
    dark = '#634f45',
    fabric = '#618581',
    soft = '#a4bfaf'
  function box(size: Triple, at: Triple, color: string, key?: string) {
    return (
      <mesh castShadow receiveShadow key={key} position={at}>
        <boxGeometry args={size} />
        <meshStandardMaterial color={color} />
      </mesh>
    )
  }
  const shelf = (y: number, key: string) => box([1, 0.045, 1], [0, y, 0], pale, key)
  function legs(h: number) {
    return [-0.42, 0.42].flatMap((x) =>
      [-0.42, 0.42].map((z) => box([0.07, h, 0.07], [x, h / 2, z], dark, x + '_' + z)),
    )
  }
  switch (kind) {
    case 'chair':
    case 'sofa':
      return (
        <>
          {legs(0.33)}
          {box([1, 0.24, 1], [0, 0.45, 0], fabric)}
          {box([1, 0.43, 0.19], [0, 0.785, -0.405], soft)}
          {kind === 'sofa' &&
            [-0.45, 0.45].map((x) => box([0.1, 0.23, 0.81], [x, 0.685, 0.095], fabric, '' + x))}
          {kind === 'sofa' && [-0.2, 0.2].map((x) => box([0.397, 0.1, 0.8], [x, 0.62, 0.095], soft, '' + x))}
        </>
      )
    case 'bed':
      return (
        <>
          {box([1, 0.28, 1], [0, 0.14, 0], wood)}
          {box([1, 0.72, 0.05], [0, 0.64, -0.475], pale)}
          {box([0.96, 0.24, 0.93], [0, 0.4, 0.02], '#fff8ea')}
          {box([0.98, 0.13, 0.58], [0, 0.585, 0.2], soft)}
          {[-0.23, 0.23].map((x) => box([0.4, 0.12, 0.18], [x, 0.58, -0.3], '#fff8ea', '' + x))}
        </>
      )
    case 'table':
    case 'desk':
      return (
        <>
          {legs(0.91)}
          {box([1, 0.09, 1], [0, 0.955, 0], wood)}
        </>
      )
    case 'wardrobe':
    case 'shelf':
      return (
        <>
          {box([1, 1, 0.06], [0, 0.5, -0.47], wood)}
          {[-0.475, 0.475].map((x) => box([0.05, 1, 1], [x, 0.5, 0], pale, '' + x))}
          {[0.0225, 0.26, 0.5, 0.74, 0.9775].map((y) => shelf(y, '' + y))}
          {kind === 'wardrobe'
            ? [-0.225, 0.225].map((x) => box([0.446, 0.95, 0.05], [x, 0.5, 0.475], '#eee2d3', '' + x))
            : box([0.04, 1, 1], [0, 0.5, 0], pale)}
        </>
      )
    case 'lamp':
      return (
        <>
          {box([0.65, 0.04, 0.65], [0, 0.02, 0], dark)}
          {box([0.07, 0.8, 0.07], [0, 0.4, 0], dark)}
          <mesh position={[0, 0.88, 0]}>
            <cylinderGeometry args={[0.28, 0.5, 0.24, 16]} />
            <meshStandardMaterial color="#f7d397" />
          </mesh>
        </>
      )
    default:
      return box([1, 1, 1], [0, 0.5, 0], wood)
  }
}

export default function FurnitureModel({ item, selected }: { item: FurnitureInstance; selected: boolean }) {
  const [kind, setKind] = useState<Primitive>('box')
  useEffect(() => {
    let active = true
    api
      .item(item.catalogId)
      .then((c) => {
        if (active && c.model.kind === 'parametric') setKind(c.model.primitive)
      })
      .catch(() => setKind('box'))
    return () => {
      active = false
    }
  }, [item.catalogId])
  return (
    <group
      userData={{ itemId: item.id }}
      position={[item.at.x / 1000, (item.elevation ?? 0) / 1000, item.at.y / 1000]}
      rotation-y={(-item.rotation * Math.PI) / 180}
      scale={[item.size.w / 1000, item.size.h / 1000, item.size.d / 1000]}
    >
      <Parts kind={kind} />
      {selected && (
        <mesh position={[0, 0.5, 0]}>
          <boxGeometry args={[1.01, 1.01, 1.01]} />
          <meshBasicMaterial transparent opacity={0.28} color="#ff9b39" depthWrite={false} />
        </mesh>
      )}
    </group>
  )
}
