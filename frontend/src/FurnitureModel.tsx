import { createContext, useContext, useEffect, useMemo, type ReactNode } from 'react'
import CustomGlbModel from './CustomGlbModel'
import { ExtrudeGeometry, Shape } from 'three'
import { RoundedBoxGeometry } from 'three/examples/jsm/geometries/RoundedBoxGeometry.js'
import { usePrimitive, type Primitive } from './lib/furniture/usePrimitive'
import type { FurnitureInstance } from './lib/plan/types.gen'
type Triple = [number, number, number]

// Cream, light oak, warm grey and sintered stone. Roughness separates cloth, wood and stone.
const cream = '#f1e9dc',
  boucle = '#f7f2e8',
  linen = '#ddd2c2',
  greige = '#cdc3b4',
  grey = '#b1a89c',
  taupe = '#978d81',
  oak = '#d9bf99',
  oakDark = '#b89a72',
  stone = '#e8e5df',
  slate = '#6f6c68',
  black = '#2f2c2a',
  white = '#f8f6f1',
  steel = '#a3a7a6',
  leather = '#b67c48',
  mirror = '#cbdde2',
  water = '#b4d8de'
const rough: Record<string, number> = {
  [stone]: 0.22,
  [mirror]: 0.08,
  [steel]: 0.35,
  [white]: 0.4,
}
type Appearance = Pick<FurnitureInstance, 'color' | 'material'>
const Finish = createContext<Appearance>({})
const finishes = {
  fabric: { color: linen, roughness: 0.93, metalness: 0 },
  leather: { color: leather, roughness: 0.45, metalness: 0 },
  wood_light: { color: oak, roughness: 0.6, metalness: 0 },
  wood_walnut: { color: '#5C4033', roughness: 0.6, metalness: 0 },
  stone: { color: stone, roughness: 0.2, metalness: 0 },
  matte_lacquer: { color: cream, roughness: 0.55, metalness: 0 },
  metal: { color: steel, roughness: 0.3, metalness: 0.85 },
  glass: { color: mirror, roughness: 0.05, metalness: 0 },
}
// Only marked surfaces follow the instance. Hardware, mirrors and trim retain their finish.
type Surface = string | { primary: string }
const primary = (color: string) => ({ primary: color })
function Paint({ color }: { color: Surface }) {
  const appearance = useContext(Finish)
  const base = typeof color === 'string' ? color : color.primary
  const override = typeof color === 'string' ? undefined : appearance
  const finish = override?.material ? finishes[override.material] : undefined
  const transparent = override?.material === 'glass'
  return (
    <meshStandardMaterial
      color={override?.color ?? finish?.color ?? base}
      roughness={finish?.roughness ?? rough[base] ?? 0.85}
      metalness={finish?.metalness ?? (base === steel ? 0.3 : 0)}
      transparent={transparent}
      depthWrite={!transparent}
      opacity={transparent ? 0.4 : 1}
    />
  )
}

// The parent group stretches a unit cube to the saved size. Rounded parts are built at true
// size and un-stretched, so a corner radius in metres stays circular on every item.
function Soft({
  size,
  at,
  color,
  r,
  real,
  flat,
}: {
  size: Triple
  at: Triple
  color: Surface
  r: number
  real: Triple
  flat?: boolean
}) {
  const [w, h, d] = [size[0] * real[0], size[1] * real[1], size[2] * real[2]]
  const geometry = useMemo(() => {
    if (!flat) return new RoundedBoxGeometry(w, h, d, 3, Math.min(r, w / 2, h / 2, d / 2))
    // Plan-view corners only: table tops and platforms keep a crisp edge profile.
    const c = Math.min(r, w / 2 - 1e-4, d / 2 - 1e-4)
    const shape = new Shape()
    shape.moveTo(-w / 2 + c, -d / 2)
    shape.lineTo(w / 2 - c, -d / 2)
    shape.absarc(w / 2 - c, -d / 2 + c, c, -Math.PI / 2, 0, false)
    shape.lineTo(w / 2, d / 2 - c)
    shape.absarc(w / 2 - c, d / 2 - c, c, 0, Math.PI / 2, false)
    shape.lineTo(-w / 2 + c, d / 2)
    shape.absarc(-w / 2 + c, d / 2 - c, c, Math.PI / 2, Math.PI, false)
    shape.lineTo(-w / 2, -d / 2 + c)
    shape.absarc(-w / 2 + c, -d / 2 + c, c, Math.PI, Math.PI * 1.5, false)
    return new ExtrudeGeometry(shape, {
      depth: h,
      bevelEnabled: false,
      curveSegments: 8,
    })
      .translate(0, 0, -h / 2)
      .rotateX(-Math.PI / 2)
  }, [w, h, d, r, flat])
  useEffect(() => () => geometry.dispose(), [geometry])
  return (
    <mesh
      geometry={geometry}
      position={at}
      scale={[1 / real[0], 1 / real[1], 1 / real[2]]}
      castShadow
      receiveShadow
    >
      <Paint color={color} />
    </mesh>
  )
}

// Unit-sized local model. Back = -Z, feet = Y zero. Never load third-party assets.
function Parts({ kind, real }: { kind: Primitive; real: Triple }) {
  let n = 0
  const position = ([x, y, z]: Triple): Triple => [kind === 'leftChaise' ? -x : x, y, z]
  function box(size: Triple, at: Triple, color: Surface) {
    return (
      <mesh castShadow receiveShadow key={n++} position={position(at)}>
        <boxGeometry args={size} />
        <Paint color={color} />
      </mesh>
    )
  }
  const soft = (size: Triple, at: Triple, color: Surface, r = 0.05) => (
    <Soft key={n++} size={size} at={position(at)} color={color} r={r} real={real} />
  )
  const slab = (size: Triple, at: Triple, color: Surface, r = 0.05) => (
    <Soft key={n++} size={size} at={position(at)} color={color} r={r} real={real} flat />
  )
  // Elliptic cylinder. `front` turns the axis towards the viewer: size = [width, thickness, height].
  function oval(size: Triple, at: Triple, color: Surface, front = false, taper = 1) {
    return (
      <mesh
        key={n++}
        position={position(at)}
        rotation-x={front ? Math.PI / 2 : 0}
        scale={size}
        castShadow
        receiveShadow
      >
        <cylinderGeometry args={[0.5, 0.5 * taper, 1, 36]} />
        <Paint color={color} />
      </mesh>
    )
  }
  const glass = (size: Triple, at: Triple) => (
    <mesh key={n++} position={position(at)}>
      <boxGeometry args={size} />
      <meshStandardMaterial transparent opacity={0.25} color={water} depthWrite={false} />
    </mesh>
  )
  const each = (xs: number[], part: (x: number) => ReactNode) => xs.flatMap(part)
  const pair = (part: (side: number) => ReactNode) => each([-1, 1], part)
  // Handle-less flat fronts. The gaps show the carcass as shadow lines.
  const fronts = (
    count: number,
    y: number,
    h: number,
    color: Surface = primary(cream),
    from = -0.5,
    to = 0.5,
  ) =>
    Array.from({ length: count }, (_, i) => {
      const w = (to - from) / count
      return box([w - 0.012 / real[0], h, 0.03], [from + w * (i + 0.5), y, 0.485], color)
    })

  const wood = primary(oak)
  const cloth = primary(linen)
  switch (kind) {
    case 'fourSeat':
    case 'moduleSeat': {
      const count = kind === 'fourSeat' ? 4 : 1
      const span = count === 4 ? 0.88 : 1
      return (
        <>
          {box([0.92, 0.1, 0.88], [0, 0.05, 0], black)}
          {soft([1, 0.28, 1], [0, 0.24, 0], cloth)}
          {Array.from({ length: count }, (_, i) => {
            const x = span * ((i + 0.5) / count - 0.5)
            return [
              soft([span / count, 0.62, 0.29], [x, 0.69, -0.355], cloth, 0.09),
              soft([span / count, 0.17, 0.71], [x, 0.465, 0.145], primary(cream), 0.07),
            ]
          })}
          {count === 4 && pair((x) => soft([0.06, 0.36, 1], [x * 0.47, 0.56, 0], cloth))}
        </>
      )
    }
    case 'curvedSofa':
      return (
        <>
          {oval([1, 0.36, 1], [0, 0.18, 0], cloth)}
          {oval([0.96, 0.2, 0.87], [0, 0.46, 0.065], primary(boucle))}
          {each([-4, -3, -2, -1, 0, 1, 2, 3, 4], (i) =>
            soft(
              [0.19, 0.64, 0.32],
              [0.405 * Math.sin(i * 0.345), 0.68, -0.34 * Math.cos(i * 0.345)],
              cloth,
              0.16,
            ),
          )}
        </>
      )
    case 'beanbag':
      return (
        <>
          {soft([1, 0.56, 1], [0, 0.28, 0], cloth, 0.34)}
          {soft([0.84, 0.82, 0.58], [0, 0.59, -0.21], cloth, 0.3)}
          {soft([0.72, 0.17, 0.6], [0, 0.52, 0.16], primary(cream), 0.1)}
        </>
      )
    case 'ottoman':
      return [
        oval([0.88, 0.12, 0.88], [0, 0.06, 0], oakDark),
        oval([1, 0.66, 1], [0, 0.45, 0], cloth),
        oval([1, 0.21, 1], [0, 0.895, 0], primary(boucle)),
      ]
    case 'roundTop':
      return [
        oval([1, 0.09, 1], [0, 0.955, 0], wood),
        oval([0.32, 0.85, 0.32], [0, 0.485, 0], wood, false, 1.35),
        oval([0.58, 0.06, 0.58], [0, 0.03, 0], oakDark),
      ]
    case 'nested':
      return [
        oval([0.64, 0.08, 1], [-0.18, 0.96, 0], primary(stone)),
        oval([0.3, 0.92, 0.47], [-0.18, 0.46, 0], taupe),
        oval([0.46, 0.08, 0.7], [0.27, 0.69, 0.12], wood),
        oval([0.25, 0.65, 0.38], [0.27, 0.325, 0.12], oakDark),
      ]
    case 'writingDesk':
    case 'extended':
    case 'longCoffee':
    case 'woodBench':
    case 'bench': {
      const leg = kind === 'bench' ? 0.7 : 0.92
      return (
        <>
          {kind === 'bench'
            ? soft([1, 0.34, 1], [0, 0.83, 0], cloth, 0.07)
            : slab([1, 0.08, 1], [0, 0.96, 0], wood)}
          {pair((x) => pair((z) => box([0.05, leg, 0.1], [x * 0.42, leg / 2, z * 0.36], oakDark)))}
          {kind === 'longCoffee' && slab([0.94, 0.06, 0.92], [0, 0.28, 0], wood)}
          {kind === 'extended' && pair((x) => box([0.004, 0.003, 0.94], [x * 0.13, 0.999, 0], taupe))}
          {kind === 'writingDesk' && box([0.8, 0.12, 0.06], [0, 0.86, -0.36], wood)}
        </>
      )
    }
    case 'woodChair':
      return (
        <>
          {slab([1, 0.06, 0.93], [0, 0.53, 0.035], wood)}
          {pair((x) => [
            box([0.08, 1, 0.08], [x * 0.4, 0.5, -0.46], oakDark),
            box([0.08, 0.5, 0.08], [x * 0.4, 0.25, 0.38], oakDark),
          ])}
          {soft([0.96, 0.2, 0.11], [0, 0.9, -0.445], wood, 0.02)}
          {each([-0.2, 0, 0.2], (x) => box([0.04, 0.34, 0.06], [x, 0.68, -0.42], wood))}
        </>
      )
    case 'floorTv':
    case 'windowSeat':
    case 'prepIsland':
    case 'lowShoe': {
      const bench = kind === 'windowSeat'
      const h = bench ? 0.8 : 0.94
      return (
        <>
          {box([0.94, 0.1, 0.88], [0, 0.05, 0], oakDark)}
          {box([1, h - 0.1, 0.96], [0, h / 2 + 0.05, -0.02], wood)}
          {fronts(bench || kind === 'prepIsland' ? 3 : 4, (h + 0.1) / 2, h - 0.14)}
          {bench
            ? soft([1, 0.2, 1], [0, 0.9, 0], cloth)
            : slab([1, 0.06, 1], [0, 0.97, 0], kind === 'prepIsland' ? primary(stone) : wood, 0.01)}
        </>
      )
    }
    case 'tv_screen':
      return [
        box([0.5, 0.46, 0.6], [0, 0.5, -0.2], black),
        soft([1, 1, 0.38], [0, 0.5, 0.29], black, 0.008),
        box([0.984, 0.97, 0.02], [0, 0.5, 0.49], primary('#27323c')),
        box([0.05, 0.006, 0.01], [0, 0.008, 0.485], steel),
      ]
    case 'bookshelf':
    case 'display':
    case 'openCloset':
      return (
        <>
          {box([1, 1, 0.04], [0, 0.5, -0.48], wood)}
          {pair((x) => box([0.035, 1, 0.96], [x * 0.4825, 0.5, 0], wood))}
          {each(
            kind === 'openCloset' ? [0.01, 0.18, 0.81, 0.99] : [0.01, 0.205, 0.4, 0.595, 0.79, 0.99],
            (y) => box([0.93, 0.02, 0.96], [0, y, 0], wood),
          )}
          {kind === 'openCloset' ? box([0.96, 0.015, 0.045], [0, 0.76, 0], steel) : null}
          {kind === 'display' ? (
            <>
              {glass([1, 1, 0.02], [0, 0.5, 0.49])}
              {each([-0.49, 0, 0.49], (x) => box([0.02, 1, 0.02], [x, 0.5, 0.49], black))}
            </>
          ) : (
            box([0.025, 1, 0.96], [kind === 'openCloset' ? -0.15 : 0, 0.5, 0.02], wood)
          )}
        </>
      )
    case 'rug':
      return (
        <>
          {slab([1, 0.7, 1], [0, 0.35, 0], cloth, 0.025)}
          {slab([0.96, 0.15, 0.94], [0, 0.775, 0], taupe, 0.015)}
          {slab([0.95, 0.15, 0.925], [0, 0.925, 0], cloth, 0.015)}
        </>
      )
    case 'plant':
      return (
        <>
          {oval([0.52, 0.25, 0.52], [0, 0.125, 0], primary(cream), false, 0.78)}
          {oval([0.47, 0.008, 0.47], [0, 0.25, 0], oakDark)}
          {oval([0.045, 0.69, 0.045], [0, 0.59, 0], oakDark)}
          {each([0, 1, 2, 3, 4, 5, 6, 7], (i) => {
            const angle = (i * Math.PI) / 2 + (i % 2) * Math.PI
            const x = Math.cos(angle),
              z = Math.sin(angle)
            return (
              <mesh
                key={i}
                position={[x * 0.21, 0.39 + i * 0.071, z * 0.21]}
                scale={[0.18 + Math.abs(x) * 0.11, 0.108, 0.18 + Math.abs(z) * 0.11]}
                castShadow
              >
                <sphereGeometry args={[1, 16, 12]} />
                <Paint color={i % 2 ? '#6c865d' : '#48684c'} />
              </mesh>
            )
          })}
          {soft([0.32, 0.2, 0.32], [0, 0.9, 0], '#6c865d', 0.15)}
        </>
      )
    case 'pendant':
      return [
        oval([0.25, 0.03, 0.25], [0, 0.985, 0], black),
        oval([0.018, 0.77, 0.018], [0, 0.585, 0], black),
        oval([0.24, 0.2, 0.24], [0, 0.11, 0], primary(cream), false, 1 / 0.24),
        oval([0.88, 0.01, 0.88], [0, 0.005, 0], white),
      ]
    case 'bunk':
    case 'crib': {
      const crib = kind === 'crib'
      return (
        <>
          {pair((x) => pair((z) => box([0.045, 1, 0.045], [x * 0.4775, 0.5, z * 0.4775], wood)))}
          {each(crib ? [0.32] : [0.14, 0.74], (y) => [
            box([1, 0.06, 1], [0, y, 0], wood),
            soft([0.92, 0.11, 0.92], [0, y + 0.085, 0], white),
            !crib && soft([0.56, 0.06, 0.19], [0, y + 0.17, -0.32], linen),
          ])}
          {pair((x) => [
            box([0.04, 0.045, 1], [x * 0.48, 0.9775, 0], wood),
            box([1, 0.045, 0.04], [0, 0.9775, x * 0.48], wood),
          ])}
          {crib ? (
            pair((z) => [
              Array.from({ length: 14 }, (_, i) =>
                box([0.017, 0.64, 0.03], [(i - 6.5) * 0.065, 0.64, z * 0.47], wood),
              ),
              box([0.04, 0.64, 1], [z * 0.48, 0.64, 0], wood),
            ])
          ) : (
            <>
              {each([0.08, 0.31], (z) => box([0.04, 0.82, 0.025], [0.48, 0.41, z], oakDark))}
              {each([0.16, 0.32, 0.48, 0.64], (y) => box([0.04, 0.02, 0.23], [0.48, y, 0.195], oakDark))}
            </>
          )}
        </>
      )
    }
    case 'twoDoors':
    case 'threeDoors':
    case 'fourDoors':
    case 'sliding': {
      const doors = kind === 'threeDoors' ? 3 : kind === 'fourDoors' ? 4 : 2
      return (
        <>
          {box([1, 1, 0.925], [0, 0.5, -0.0375], wood)}
          {Array.from({ length: doors }, (_, i) => {
            const x = (i + 0.5) / doors - 0.5
            const z = kind === 'sliding' && i === 0 ? 0.445 : 0.475
            return [
              box([1 / doors - 0.006, 0.976, 0.04], [x, 0.5, z], primary(cream)),
              box([0.009, 0.23, 0.01], [x + ((i % 2 ? -1 : 1) * 0.36) / doors, 0.5, z + 0.02], oakDark),
            ]
          })}
        </>
      )
    }
    case 'cornerDesk':
    case 'cornerCloset':
    case 'cornerCounter': {
      const desk = kind === 'cornerDesk'
      const closet = kind === 'cornerCloset'
      const top = kind === 'cornerCounter' ? primary(stone) : wood
      return (
        <>
          {box([1, 0.045, 0.4], [0, 0.9775, -0.3], top)}
          {box([0.32, 0.045, 0.6], [0.34, 0.9775, 0.2], top)}
          {desk ? (
            <>
              {each([-0.46, 0.46], (x) =>
                each([-0.46, -0.14], (z) => box([0.04, 0.955, 0.05], [x, 0.4775, z], black)),
              )}
              {each([0.22, 0.46], (x) => box([0.04, 0.955, 0.05], [x, 0.4775, 0.46], black))}
            </>
          ) : (
            <>
              {box([1, 0.955, 0.37], [0, 0.4775, -0.315], wood)}
              {box([0.3, 0.955, 0.63], [0.35, 0.4775, 0.185], wood)}
              {each([-0.386, -0.16, 0.066], (x) =>
                box([0.22, 0.92, 0.03], [x, 0.48, -0.115], primary(cream)),
              )}
              {pair((z) => box([0.02, 0.92, 0.29], [0.19, 0.48, 0.2 + z * 0.15], primary(cream)))}
              {!closet && [
                box([0.28, 0.003, 0.26], [-0.29, 0.999, -0.3], steel),
                box([0.23, 0.003, 0.33], [0.34, 0.999, 0.2], black),
              ]}
            </>
          )}
        </>
      )
    }
    case 'dresser':
    case 'mobile': {
      const mobile = kind === 'mobile'
      return (
        <>
          {box([1, 0.92, 0.96], [0, 0.54, -0.02], wood)}
          {pair((x) =>
            pair((z) => oval([0.07, 0.08, 0.1], [x * 0.42, 0.04, z * 0.4], mobile ? black : oakDark)),
          )}
          {each([0.24, 0.54, 0.84], (y) => [
            fronts(mobile ? 1 : 2, y, 0.28),
            each(mobile ? [0] : [-0.25, 0.25], (x) => box([0.15, 0.02, 0.01], [x, y + 0.06, 0.499], oakDark)),
          ])}
        </>
      )
    }
    case 'mirror':
    case 'mirrorCabinet':
      return [
        soft([1, 1, 0.94], [0, 0.5, -0.03], wood, 0.02),
        box([0.91, 0.97, 0.06], [0, 0.5, 0.47], mirror),
        kind === 'mirrorCabinet' && box([0.03, 1, 0.08], [-0.485, 0.5, 0.46], oakDark),
      ]
    case 'piano':
      return (
        <>
          {pair((x) => box([0.045, 0.82, 0.9], [x * 0.4775, 0.41, -0.05], primary(slate)))}
          {box([0.94, 0.42, 0.05], [0, 0.54, -0.42], primary(slate))}
          {box([1, 0.11, 1], [0, 0.78, 0], primary(slate))}
          {box([1, 0.165, 0.52], [0, 0.9175, -0.24], primary(slate))}
          {Array.from({ length: 52 }, (_, i) => [
            box([0.017, 0.05, 0.47], [(i - 25.5) * 0.018, 0.86, 0.265], white),
            i < 51 &&
              ![1, 4].includes(i % 7) &&
              box([0.01, 0.04, 0.27], [(i - 25) * 0.018, 0.905, 0.165], black),
          ])}
        </>
      )
    case 'singleFridge':
    case 'doubleFridge':
    case 'fourFridge':
    case 'appliance': {
      const single = kind === 'singleFridge' || kind === 'appliance'
      return (
        <>
          {soft([1, 1, 0.88], [0, 0.5, -0.06], primary(steel), 0.015)}
          {each(single ? [0.5] : [0.23, 0.73], (y) => [
            each(kind === 'fourFridge' ? [-0.25, 0.25] : [0], (x) =>
              soft(
                [x ? 0.486 : 0.99, single ? 0.97 : y < 0.5 ? 0.44 : 0.52, 0.11],
                [x, y, 0.435],
                primary(stone),
                0.012,
              ),
            ),
            box([0.8, 0.019, 0.01], [0, single ? 0.85 : y < 0.5 ? 0.42 : 0.5, 0.495], slate),
          ])}
          {kind === 'appliance' && box([0.94, 0.09, 0.01], [0, 0.93, 0.495], black)}
        </>
      )
    }
    case 'topLoad':
      return [
        soft([1, 0.93, 1], [0, 0.465, 0], primary(white), 0.025),
        slab([0.97, 0.07, 0.79], [0, 0.965, 0.09], slate),
        slab([0.78, 0.01, 0.61], [0, 0.995, 0.09], black),
        box([0.98, 0.065, 0.18], [0, 0.9625, -0.405], steel),
        box([0.38, 0.01, 0.1], [0, 0.995, -0.405], black),
      ]
    case 'robot':
      return [
        soft([1, 1, 0.56], [0, 0.5, -0.22], primary(cream)),
        box([0.85, 0.32, 0.1], [0, 0.16, 0.06], black),
        oval([0.82, 0.18, 0.72], [0, 0.09, 0.14], primary(white)),
        oval([0.22, 0.06, 0.2], [0, 0.21, 0.2], slate),
      ]
    case 'waterCooler':
      return [
        soft([1, 1, 0.88], [0, 0.5, -0.06], primary(white), 0.025),
        box([0.8, 0.32, 0.05], [0, 0.68, 0.37], slate),
        box([0.84, 0.02, 0.16], [0, 0.51, 0.42], steel),
        pair((x) => oval([0.09, 0.08, 0.12], [x * 0.17, 0.8, 0.43], black)),
      ]
    case 'ac':
      return [
        soft([1, 1, 1], [0, 0.5, 0], primary(white), 0.05),
        box([0.89, 0.15, 0.08], [0, 0.21, 0.46], slate),
        box([0.86, 0.035, 0.1], [0, 0.21, 0.45], steel),
        box([0.05, 0.05, 0.01], [0.36, 0.55, 0.495], mirror),
      ]
    case 'doubleSink':
    case 'sink_cabinet':
    case 'pedestal': {
      const double = kind === 'doubleSink'
      return (
        <>
          {kind === 'pedestal' ? (
            oval([0.4, 0.76, 0.44], [0, 0.38, 0], primary(white), false, 0.85)
          ) : (
            <>
              {box([1, 0.72, 0.96], [0, 0.36, -0.02], wood)}
              {fronts(double ? 4 : 2, 0.36, 0.68)}
            </>
          )}
          {slab([1, 0.05, 1], [0, 0.745, 0], primary(stone), kind === 'pedestal' ? 0.2 : 0.025)}
          {each(double ? [-0.25, 0.25] : [0], (x) => [
            oval([double ? 0.41 : 0.82, 0.16, 0.7], [x, 0.85, 0.09], primary(white), false, 0.74),
            oval([double ? 0.36 : 0.72, 0.01, 0.59], [x, 0.931, 0.09], water),
            box([0.03, 0.23, 0.05], [x, 0.885, -0.36], steel),
            box([0.03, 0.03, 0.24], [x, 0.985, -0.265], steel),
          ])}
        </>
      )
    }
    case 'insetTub':
      return [
        box([1, 0.95, 1], [0, 0.475, 0], primary(stone)),
        slab([1, 0.05, 1], [0, 0.975, 0], primary(white), 0.02),
        slab([0.89, 0.01, 0.79], [0, 0.996, 0], water, 0.18),
        oval([0.05, 0.01, 0.1], [-0.33, 0.998, 0], steel),
      ]
    case 'towel_rack':
      return (
        <>
          {pair((x) => [
            box([0.06, 1, 0.35], [x * 0.47, 0.5, 0.325], primary(steel)),
            pair((y) => box([0.06, 0.05, 0.74], [x * 0.47, 0.5 + y * 0.4, -0.13], slate)),
          ])}
          {each([0.06, 0.17, 0.28, 0.5, 0.61, 0.72, 0.83, 0.94], (y) =>
            box([0.9, 0.025, 0.24], [0, y, 0.325], primary(steel)),
          )}
        </>
      )
    case 'cat_tree':
      return [
        slab([1, 0.04, 1], [0, 0.02, 0], wood),
        oval([0.16, 0.91, 0.16], [-0.2, 0.495, -0.2], linen),
        oval([0.16, 0.55, 0.16], [0.23, 0.315, 0.2], linen),
        oval([0.58, 0.05, 0.58], [-0.2, 0.975, -0.2], cloth),
        oval([0.54, 0.05, 0.54], [0.23, 0.6, 0.2], cloth),
        soft([0.59, 0.23, 0.58], [-0.2, 0.21, -0.2], cloth),
        oval([0.32, 0.02, 0.14], [-0.2, 0.2, 0.09], black, true),
      ]
    case 'pet_bed':
      return [
        soft([1, 0.54, 1], [0, 0.27, 0], cloth, 0.14),
        soft([0.8, 0.2, 0.78], [0, 0.6, 0.04], primary(cream), 0.06),
        soft([1, 0.7, 0.22], [0, 0.65, -0.39], cloth, 0.08),
        pair((x) => soft([0.18, 0.72, 0.89], [x * 0.41, 0.63, 0.045], cloth, 0.08)),
      ]

    case 'sofa': // cloud sofa: puffed boucle on a low base, no visible legs
      return (
        <>
          {soft([1, 0.42, 1], [0, 0.21, 0], primary(cream), 0.12)}
          {pair((s) => [
            soft([0.5, 0.62, 0.36], [s * 0.25, 0.69, -0.32], primary(boucle), 0.16),
            soft([0.17, 0.36, 0.68], [s * 0.415, 0.58, 0.12], primary(boucle), 0.1),
            soft([0.325, 0.17, 0.62], [s * 0.166, 0.47, 0.17], primary(boucle), 0.07),
          ])}
        </>
      )
    case 'threeSeat': // low-back armless modules on a recessed plinth
      return (
        <>
          {box([0.96, 0.12, 0.92], [0, 0.06, 0], black)}
          {each([-0.3335, 0, 0.3335], (x) => [
            soft([0.329, 0.42, 1], [x, 0.31, 0], primary(greige), 0.04),
            soft([0.329, 0.5, 0.3], [x, 0.75, -0.35], primary(greige), 0.06),
            soft([0.3, 0.13, 0.64], [x, 0.56, 0.15], primary(linen), 0.05),
          ])}
        </>
      )
    case 'leftChaise':
    case 'sectional': // pet-friendly weave, chaise on the right
      return (
        <>
          {soft([1, 0.45, 0.56], [0, 0.225, -0.22], primary(grey), 0.06)}
          {soft([0.34, 0.45, 0.5], [0.33, 0.225, 0.25], primary(grey), 0.06)}
          {soft([1, 0.55, 0.16], [0, 0.725, -0.42], primary(taupe), 0.06)}
          {soft([0.08, 0.3, 0.4], [-0.46, 0.6, -0.14], primary(taupe), 0.04)}
          {each([-0.27, 0.03], (x) => soft([0.29, 0.13, 0.4], [x, 0.515, -0.14], primary(grey), 0.05))}
          {soft([0.3, 0.13, 0.82], [0.34, 0.515, 0.07], primary(grey), 0.05)}
          {each([-0.27, 0.03, 0.33], (x) => soft([0.27, 0.3, 0.1], [x, 0.72, -0.3], primary(linen), 0.06))}
        </>
      )
    case 'armchair': // boucle tub chair on short oak feet
      return (
        <>
          {soft([1, 0.36, 0.9], [0, 0.34, 0.05], primary(boucle), 0.2)}
          {soft([1, 0.72, 0.34], [0, 0.64, -0.33], primary(boucle), 0.16)}
          {pair((s) => [
            soft([0.2, 0.4, 0.72], [s * 0.4, 0.56, 0.02], primary(boucle), 0.09),
            pair((z) => oval([0.07, 0.17, 0.07], [s * 0.34, 0.085, z * 0.32], oak)),
          ])}
        </>
      )
    case 'coffee': // cloud top from overlapping ovals on three chunky legs
      return (
        <>
          {oval([0.62, 0.13, 0.8], [-0.19, 0.935, 0.05], primary(cream))}
          {oval([0.62, 0.13, 1], [0.19, 0.935, 0], primary(cream))}
          {oval([0.5, 0.13, 0.6], [-0.02, 0.935, -0.2], primary(cream))}
          {oval([0.15, 0.88, 0.24], [-0.24, 0.44, 0.1], primary(cream))}
          {oval([0.15, 0.88, 0.24], [0.26, 0.44, 0.14], primary(cream))}
          {oval([0.15, 0.88, 0.24], [0.06, 0.44, -0.24], primary(cream))}
        </>
      )
    case 'tv': // wall-hung: the plan elevation lifts the whole body off the floor
      return (
        <>
          {box([1, 0.94, 0.96], [0, 0.47, -0.02], primary(oak))}
          {box([1, 0.06, 1], [0, 0.97, 0], primary(oak))}
          {fronts(3, 0.47, 0.88)}
          {box([0.3, 0.5, 0.005], [0, 0.47, 0.5], black)}
        </>
      )
    case 'table': // rounded light-oak top on turned legs
      return (
        <>
          {slab([1, 0.06, 1], [0, 0.97, 0], primary(oak), 0.12)}
          {pair((x) => pair((z) => oval([0.07, 0.94, 0.1], [x * 0.38, 0.47, z * 0.36], oak, false, 0.6)))}
        </>
      )
    case 'stoneTable': // thin sintered-stone top on black slab legs
      return (
        <>
          {slab([1, 0.025, 1], [0, 0.9875, 0], primary(stone), 0.03)}
          {box([0.86, 0.045, 0.7], [0, 0.9525, 0], black)}
          {pair((x) => box([0.05, 0.93, 0.6], [x * 0.34, 0.465, 0], black))}
        </>
      )
    case 'chair': // upholstered seat wrapped by a curved back
      return (
        <>
          {soft([1, 0.11, 0.9], [0, 0.545, 0.05], primary(cream), 0.04)}
          {soft([0.62, 0.36, 0.1], [0, 0.82, -0.45], primary(cream), 0.04)}
          {pair((s) => [
            soft([0.22, 0.36, 0.28], [s * 0.39, 0.82, -0.36], primary(cream), 0.05),
            pair((z) => oval([0.09, 0.5, 0.08], [s * 0.38, 0.25, z * 0.34 + 0.05], oak, false, 0.6)),
          ])}
        </>
      )
    case 'stool': // counter height, saddle leather on a black frame
      return (
        <>
          {soft([1, 0.07, 0.9], [0, 0.745, 0.05], primary(leather), 0.03)}
          {soft([0.9, 0.2, 0.08], [0, 0.9, -0.46], primary(leather), 0.03)}
          {pair((x) => [
            box([0.05, 0.14, 0.05], [x * 0.34, 0.84, -0.45], black),
            pair((z) => box([0.05, 0.72, 0.05], [x * 0.42, 0.36, z * 0.38 + 0.03], black)),
          ])}
          {box([0.84, 0.03, 0.04], [0, 0.3, 0.41], black)}
        </>
      )
    case 'pantry': // tall dining cabinet with an open appliance niche and stone shelf
      return (
        <>
          {box([1, 0.42, 0.96], [0, 0.21, -0.02], primary(oak))}
          {box([1, 0.36, 0.96], [0, 0.82, -0.02], primary(oak))}
          {box([1, 0.22, 0.06], [0, 0.53, -0.47], primary(oak))}
          {pair((x) => box([0.03, 0.22, 0.96], [x * 0.485, 0.53, -0.02], primary(oak)))}
          {box([0.94, 0.012, 0.9], [0, 0.426, 0.0], primary(stone))}
          {box([0.22, 0.13, 0.36], [-0.2, 0.497, -0.12], black)}
          {box([0.26, 0.1, 0.4], [0.2, 0.482, -0.12], steel)}
          {fronts(2, 0.21, 0.4)}
          {fronts(2, 0.82, 0.34)}
        </>
      )
    case 'bed': // upholstered low platform with a padded headboard
    case 'singleBed': {
      // oak platform that overhangs a recessed plinth
      const single = kind === 'singleBed'
      return (
        <>
          {single ? (
            <>
              {box([0.86, 0.16, 0.82], [0, 0.08, 0], oakDark)}
              {slab([1, 0.12, 0.97], [0, 0.22, 0.015], primary(oak), 0.03)}
              {box([1, 0.72, 0.035], [0, 0.64, -0.4825], primary(oak))}
            </>
          ) : (
            <>
              {soft([1, 0.3, 0.94], [0, 0.15, 0.03], primary(greige), 0.04)}
              {soft([1, 1, 0.07], [0, 0.5, -0.465], primary(greige), 0.03)}
            </>
          )}
          {soft([0.93, 0.26, 0.87], [0, 0.43, 0.04], white, 0.05)}
          {soft([0.95, 0.1, 0.52], [0, 0.55, 0.215], linen, 0.03)}
          {each(single ? [0] : [-0.23, 0.23], (x) =>
            soft([single ? 0.62 : 0.38, 0.12, 0.17], [x, 0.61, -0.31], white, 0.04),
          )}
        </>
      )
    }
    case 'drawers': // wall-hung nightstand with a finger groove instead of handles
      return (
        <>
          {soft([1, 1, 0.95], [0, 0.5, -0.025], primary(oak), 0.015)}
          {box([0.95, 0.05, 0.03], [0, 0.5, 0.465], black)}
          {each([0.255, 0.745], (y) => fronts(1, y, 0.44, primary(cream), -0.48, 0.48))}
        </>
      )
    case 'wardrobe': // floor-to-ceiling system wardrobe
    case 'cabinet': {
      const doors = kind === 'wardrobe' ? 4 : 2
      return (
        <>
          {box([1, 1, 0.96], [0, 0.5, -0.02], primary(oak))}
          {fronts(doors, 0.36, 0.66)}
          {fronts(doors, 0.84, 0.28)}
        </>
      )
    }
    case 'vanity': // dressing table that doubles as a desk, round mirror at the back
      return (
        <>
          {slab([1, 0.03, 1], [0, 0.562, 0], primary(oak), 0.05)}
          {box([0.9, 0.07, 0.82], [0, 0.512, 0], primary(cream))}
          {pair((x) =>
            pair((z) => oval([0.045, 0.55, 0.1], [x * 0.43, 0.275, z * 0.38], primary(oak), false, 0.6)),
          )}
          {box([0.04, 0.08, 0.03], [0, 0.6, -0.48], primary(oak))}
          {oval([0.5, 0.02, 0.4], [0, 0.8, -0.488], primary(oak), true)}
          {oval([0.46, 0.02, 0.36], [0, 0.8, -0.474], mirror, true)}
        </>
      )
    case 'desk': // sit-stand desk: two lifting columns on T feet
      return (
        <>
          {slab([1, 0.04, 1], [0, 0.98, 0], primary(oak), 0.03)}
          {box([0.72, 0.05, 0.1], [0, 0.935, 0], white)}
          {pair((x) => [
            box([0.06, 0.92, 0.1], [x * 0.38, 0.5, 0], white),
            box([0.07, 0.04, 0.86], [x * 0.38, 0.02, 0], white),
          ])}
          {box([0.1, 0.018, 0.04], [0.3, 0.951, 0.46], black)}
        </>
      )
    case 'office': // mesh ergonomic chair: headrest, lumbar pad, five-star base
      return (
        <>
          {[0, 1, 2, 3, 4].map((k) => (
            <group key={k} rotation-y={(k * 2 * Math.PI) / 5}>
              {box([0.06, 0.03, 0.46], [0, 0.055, 0.23], white)}
              {oval([0.08, 0.04, 0.08], [0, 0.02, 0.46], black)}
            </group>
          ))}
          {oval([0.09, 0.33, 0.09], [0, 0.215, 0], steel)}
          {soft([0.78, 0.07, 0.74], [0, 0.415, 0.04], primary(slate), 0.04)}
          {box([0.06, 0.5, 0.04], [0, 0.64, -0.44], white)}
          {soft([0.72, 0.4, 0.06], [0, 0.68, -0.39], primary(grey), 0.05)}
          {soft([0.5, 0.1, 0.05], [0, 0.55, -0.345], primary(slate), 0.02)}
          {soft([0.4, 0.1, 0.08], [0, 0.95, -0.46], primary(slate), 0.03)}
          {pair((x) => [
            box([0.05, 0.14, 0.05], [x * 0.43, 0.5, 0], white),
            soft([0.14, 0.025, 0.36], [x * 0.43, 0.58, 0.02], primary(slate), 0.01),
          ])}
        </>
      )
    case 'shelf': // open shelving with a pegboard upper back
      return (
        <>
          {pair((x) => box([0.04, 1, 1], [x * 0.48, 0.5, 0], primary(oak)))}
          {each([0.015, 0.25, 0.485, 0.985], (y) => box([0.92, 0.03, 1], [0, y, 0], primary(oak)))}
          {box([0.92, 0.47, 0.03], [0, 0.735, -0.485], primary(cream))}
          {each([-0.3, -0.1, 0.1, 0.3], (x) =>
            each([0.58, 0.68, 0.78, 0.88], (y) => oval([0.025, 0.02, 0.012], [x, y, -0.468], oakDark, true)),
          )}
          {box([0.4, 0.02, 0.4], [-0.2, 0.73, -0.27], primary(oak))}
        </>
      )
    case 'counter': // straight kitchen run, stone worktop, undermount sink and induction hob
      return (
        <>
          {box([1, 0.1, 0.86], [0, 0.05, -0.07], black)}
          {box([1, 0.82, 0.96], [0, 0.51, -0.02], primary(oak))}
          {fronts(4, 0.51, 0.8)}
          {box([1, 0.04, 1], [0, 0.94, 0], primary(stone))}
          {box([0.24, 0.004, 0.6], [-0.28, 0.962, 0.02], slate)}
          {box([0.012, 0.04, 0.03], [-0.28, 0.98, -0.42], black)}
          {box([0.012, 0.01, 0.22], [-0.28, 0.995, -0.32], black)}
          {box([0.28, 0.004, 0.62], [0.26, 0.962, 0], black)}
          {each([0.19, 0.33], (x) => oval([0.1, 0.003, 0.4], [x, 0.9655, 0], slate))}
        </>
      )
    case 'island': // waterfall stone worktop with a seating overhang at the front
      return (
        <>
          {box([1, 0.05, 1], [0, 0.975, 0], primary(stone))}
          {pair((x) => box([0.035, 0.95, 1], [x * 0.4825, 0.475, 0], primary(stone)))}
          {box([0.93, 0.95, 0.66], [0, 0.475, -0.16], primary(oak))}
          {each([-0.31, 0, 0.31], (x) => box([0.3, 0.86, 0.02], [x, 0.48, -0.49], primary(cream)))}
        </>
      )
    case 'fridge': // side-by-side doors with slim vertical handles
      return (
        <>
          {soft([1, 1, 0.9], [0, 0.5, -0.05], primary(greige), 0.01)}
          {pair((x) => [
            box([0.49, 0.96, 0.09], [x * 0.25, 0.5, 0.445], primary(stone)),
            box([0.015, 0.5, 0.01], [x * 0.035, 0.55, 0.495], steel),
          ])}
        </>
      )
    case 'washer': // front-loading washer-dryer
      return (
        <>
          {soft([1, 1, 0.91], [0, 0.5, -0.045], primary(white), 0.015)}
          {box([0.97, 0.12, 0.04], [0, 0.9, 0.429], black)}
          {oval([0.12, 0.04, 0.09], [0.32, 0.9, 0.46], steel, true)}
          {oval([0.8, 0.065, 0.57], [0, 0.43, 0.432], steel, true)}
          {oval([0.63, 0.04, 0.45], [0, 0.43, 0.48], black, true)}
        </>
      )
    case 'twoPiece':
    case 'toilet': // closed soft lid and a side control arm for the washlet seat
      return (
        <>
          {soft([0.92, 1, 0.27], [0, 0.5, -0.365], primary(white), 0.03)}
          {box([0.22, 0.012, 0.1], [0, 0.994, -0.36], steel)}
          {oval([0.62, 0.36, 0.56], [0, 0.18, 0.08], primary(white))}
          {oval([1, 0.2, 0.76], [0, 0.43, 0.12], primary(white))}
          {oval([0.94, 0.05, 0.72], [0, 0.555, 0.12], primary(white))}
          {kind === 'toilet' && box([0.07, 0.045, 0.3], [0.465, 0.59, 0.02], greige)}
        </>
      )
    case 'basin': // wall-hung vanity, vessel basin, and a mirror cabinet above
      return (
        <>
          {soft([1, 0.3, 0.96], [0, 0.15, -0.02], primary(oak), 0.015)}
          {fronts(1, 0.15, 0.25, primary(cream), -0.48, 0.48)}
          {box([1, 0.02, 1], [0, 0.31, 0], primary(stone))}
          {oval([0.5, 0.07, 0.7], [0, 0.355, 0.06], white, false, 0.7)}
          {oval([0.42, 0.004, 0.58], [0, 0.391, 0.06], water)}
          {box([0.03, 0.1, 0.05], [0, 0.37, -0.42], black)}
          {box([0.03, 0.014, 0.22], [0, 0.427, -0.33], black)}
          {box([0.9, 0.45, 0.28], [0, 0.775, -0.36], primary(oak))}
          {box([0.88, 0.43, 0.01], [0, 0.775, -0.215], mirror)}
        </>
      )
    case 'bathtub': // freestanding oval tub
      return (
        <>
          {oval([1, 1, 1], [0, 0.5, 0], primary(white), false, 0.82)}
          {oval([0.88, 0.012, 0.86], [0, 0.996, 0], water)}
          {oval([0.05, 0.012, 0.08], [0, 0.998, 0.3], steel)}
        </>
      )
    case 'linearShower':
    case 'shower': // walk-in enclosure: clear glass, matte black frame and rain head
      return (
        <>
          {box([1, 0.04, 1], [0, 0.02, 0], primary(stone))}
          {oval([0.13, 0.008, 0.13], [0, 0.044, 0], black)}
          {pair((x) => [
            box([0.03, 1, 0.03], [x * 0.485, 0.5, -0.485], black),
            box([0.03, 1, 0.03], [x * 0.485, 0.5, 0.485], black),
            kind === 'shower' && glass([0.015, 0.94, 0.94], [x * 0.49, 0.51, 0]),
          ])}
          {box([1, 0.02, 0.03], [0, 0.99, 0.485], black)}
          {kind === 'linearShower' && glass([0.5, 0.94, 0.015], [0.24, 0.51, 0.46])}
          {glass([0.5, 0.94, 0.015], [-0.235, 0.51, 0.49])}
          {box([0.03, 0.72, 0.03], [0, 0.62, -0.46], black)}
          {box([0.03, 0.02, 0.36], [0, 0.97, -0.29], black)}
          {oval([0.26, 0.02, 0.26], [0, 0.95, -0.1], black)}
        </>
      )
    case 'shoe': // wall-hung entry unit: tall shoe cabinet beside a bench niche with hooks
      return (
        <>
          {box([0.67, 1, 0.96], [-0.165, 0.5, -0.02], primary(oak))}
          {fronts(2, 0.5, 0.98, primary(cream), -0.5, 0.17)}
          {box([0.33, 0.13, 1], [0.335, 0.065, 0], primary(oak))}
          {soft([0.31, 0.025, 0.9], [0.335, 0.1425, 0.03], primary(linen), 0.01)}
          {box([0.33, 0.45, 0.03], [0.335, 0.355, -0.485], primary(cream))}
          {each([0.27, 0.4], (x) => oval([0.03, 0.06, 0.012], [x, 0.5, -0.44], oakDark, true))}
          {box([0.33, 0.42, 0.96], [0.335, 0.79, -0.02], primary(oak))}
          {fronts(1, 0.79, 0.4, primary(cream), 0.17, 0.5)}
        </>
      )
    case 'lamp':
      return (
        <>
          {oval([0.65, 0.04, 0.65], [0, 0.02, 0], black)}
          {box([0.05, 0.8, 0.05], [0, 0.4, 0], black)}
          {oval([1, 0.24, 1], [0, 0.88, 0], primary(cream), false, 0.56)}
        </>
      )
    case 'box':
      return box([1, 1, 1], [0, 0.5, 0], wood)
  }
  return kind satisfies never
}

export default function FurnitureModel({ item, selected, projectId }: { projectId?:string; item: FurnitureInstance; selected: boolean }) {
  const kind = usePrimitive(item.catalogId)
  const real: Triple = [item.size.w / 1000, item.size.h / 1000, item.size.d / 1000]
  return (
    <group
      userData={{ itemId: item.id }}
      position={[item.at.x / 1000, (item.elevation ?? 0) / 1000, item.at.y / 1000]}
      rotation-y={(-item.rotation * Math.PI) / 180}
      scale={real}
    >
      {projectId && item.catalogId.startsWith('custom_') ? (
        <CustomGlbModel projectId={projectId} itemId={item.catalogId} />
      ) : (
        <Finish.Provider value={item}>
          <Parts kind={kind} real={real} />
        </Finish.Provider>
      )}
      {selected && (
        <mesh position={[0, 0.5, 0]}>
          <boxGeometry args={[1.01, 1.01, 1.01]} />
          <meshBasicMaterial transparent opacity={0.28} color="#ff9b39" depthWrite={false} />
        </mesh>
      )}
    </group>
  )
}
