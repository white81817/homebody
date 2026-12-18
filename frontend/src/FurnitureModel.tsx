import { useEffect, useMemo, type ReactNode } from 'react'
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
function Paint({ color }: { color: string }) {
  return (
    <meshStandardMaterial
      color={color}
      roughness={rough[color] ?? 0.85}
      metalness={color === steel ? 0.3 : 0}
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
  color: string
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
  function box(size: Triple, at: Triple, color: string) {
    return (
      <mesh castShadow receiveShadow key={n++} position={at}>
        <boxGeometry args={size} />
        <Paint color={color} />
      </mesh>
    )
  }
  const soft = (size: Triple, at: Triple, color: string, r = 0.05) => (
    <Soft key={n++} size={size} at={at} color={color} r={r} real={real} />
  )
  const slab = (size: Triple, at: Triple, color: string, r = 0.05) => (
    <Soft key={n++} size={size} at={at} color={color} r={r} real={real} flat />
  )
  // Elliptic cylinder. `front` turns the axis towards the viewer: size = [width, thickness, height].
  function oval(size: Triple, at: Triple, color: string, front = false, taper = 1) {
    return (
      <mesh
        key={n++}
        position={at}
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
    <mesh key={n++} position={at}>
      <boxGeometry args={size} />
      <meshStandardMaterial transparent opacity={0.25} color={water} depthWrite={false} />
    </mesh>
  )
  const each = (xs: number[], part: (x: number) => ReactNode) => xs.flatMap(part)
  const pair = (part: (side: number) => ReactNode) => each([-1, 1], part)
  // Handle-less flat fronts. The gaps show the carcass as shadow lines.
  const fronts = (count: number, y: number, h: number, color = cream, from = -0.5, to = 0.5) =>
    Array.from({ length: count }, (_, i) => {
      const w = (to - from) / count
      return box([w - 0.012 / real[0], h, 0.03], [from + w * (i + 0.5), y, 0.485], color)
    })

  switch (kind) {
    case 'sofa': // cloud sofa: puffed boucle on a low base, no visible legs
      return (
        <>
          {soft([1, 0.42, 1], [0, 0.21, 0], cream, 0.12)}
          {pair((s) => [
            soft([0.5, 0.62, 0.36], [s * 0.25, 0.69, -0.32], boucle, 0.16),
            soft([0.17, 0.36, 0.68], [s * 0.415, 0.58, 0.12], boucle, 0.1),
            soft([0.325, 0.17, 0.62], [s * 0.166, 0.47, 0.17], boucle, 0.07),
          ])}
        </>
      )
    case 'threeSeat': // low-back armless modules on a recessed plinth
      return (
        <>
          {box([0.96, 0.12, 0.92], [0, 0.06, 0], black)}
          {each([-0.3335, 0, 0.3335], (x) => [
            soft([0.329, 0.42, 1], [x, 0.31, 0], greige, 0.04),
            soft([0.329, 0.5, 0.3], [x, 0.75, -0.35], greige, 0.06),
            soft([0.3, 0.13, 0.64], [x, 0.56, 0.15], linen, 0.05),
          ])}
        </>
      )
    case 'sectional': // pet-friendly weave, chaise on the right
      return (
        <>
          {soft([1, 0.45, 0.56], [0, 0.225, -0.22], grey, 0.06)}
          {soft([0.34, 0.45, 0.5], [0.33, 0.225, 0.25], grey, 0.06)}
          {soft([1, 0.55, 0.16], [0, 0.725, -0.42], taupe, 0.06)}
          {soft([0.08, 0.3, 0.4], [-0.46, 0.6, -0.14], taupe, 0.04)}
          {each([-0.27, 0.03], (x) => soft([0.29, 0.13, 0.4], [x, 0.515, -0.14], grey, 0.05))}
          {soft([0.3, 0.13, 0.82], [0.34, 0.515, 0.07], grey, 0.05)}
          {each([-0.27, 0.03, 0.33], (x) => soft([0.27, 0.3, 0.1], [x, 0.72, -0.3], linen, 0.06))}
        </>
      )
    case 'armchair': // boucle tub chair on short oak feet
      return (
        <>
          {soft([1, 0.36, 0.9], [0, 0.34, 0.05], boucle, 0.2)}
          {soft([1, 0.72, 0.34], [0, 0.64, -0.33], boucle, 0.16)}
          {pair((s) => [
            soft([0.2, 0.4, 0.72], [s * 0.4, 0.56, 0.02], boucle, 0.09),
            pair((z) => oval([0.07, 0.17, 0.07], [s * 0.34, 0.085, z * 0.32], oak)),
          ])}
        </>
      )
    case 'coffee': // cloud top from overlapping ovals on three chunky legs
      return (
        <>
          {oval([0.62, 0.13, 0.8], [-0.19, 0.935, 0.05], cream)}
          {oval([0.62, 0.13, 1], [0.19, 0.935, 0], cream)}
          {oval([0.5, 0.13, 0.6], [-0.02, 0.935, -0.2], cream)}
          {oval([0.15, 0.88, 0.24], [-0.24, 0.44, 0.1], cream)}
          {oval([0.15, 0.88, 0.24], [0.26, 0.44, 0.14], cream)}
          {oval([0.15, 0.88, 0.24], [0.06, 0.44, -0.24], cream)}
        </>
      )
    case 'tv': // wall-hung: the plan elevation lifts the whole body off the floor
      return (
        <>
          {box([1, 0.94, 0.96], [0, 0.47, -0.02], oak)}
          {box([1, 0.06, 1], [0, 0.97, 0], oak)}
          {fronts(3, 0.47, 0.88)}
          {box([0.3, 0.5, 0.005], [0, 0.47, 0.5], black)}
        </>
      )
    case 'table': // rounded light-oak top on turned legs
      return (
        <>
          {slab([1, 0.06, 1], [0, 0.97, 0], oak, 0.12)}
          {pair((x) => pair((z) => oval([0.07, 0.94, 0.1], [x * 0.38, 0.47, z * 0.36], oak, false, 0.6)))}
        </>
      )
    case 'stoneTable': // thin sintered-stone top on black slab legs
      return (
        <>
          {slab([1, 0.025, 1], [0, 0.9875, 0], stone, 0.03)}
          {box([0.86, 0.045, 0.7], [0, 0.9525, 0], black)}
          {pair((x) => box([0.05, 0.93, 0.6], [x * 0.34, 0.465, 0], black))}
        </>
      )
    case 'chair': // upholstered seat wrapped by a curved back
      return (
        <>
          {soft([1, 0.11, 0.9], [0, 0.545, 0.05], cream, 0.04)}
          {soft([0.62, 0.36, 0.1], [0, 0.82, -0.45], cream, 0.04)}
          {pair((s) => [
            soft([0.22, 0.36, 0.28], [s * 0.39, 0.82, -0.36], cream, 0.05),
            pair((z) => oval([0.09, 0.5, 0.08], [s * 0.38, 0.25, z * 0.34 + 0.05], oak, false, 0.6)),
          ])}
        </>
      )
    case 'stool': // counter height, saddle leather on a black frame
      return (
        <>
          {soft([1, 0.07, 0.9], [0, 0.745, 0.05], leather, 0.03)}
          {soft([0.9, 0.2, 0.08], [0, 0.9, -0.46], leather, 0.03)}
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
          {box([1, 0.42, 0.96], [0, 0.21, -0.02], oak)}
          {box([1, 0.36, 0.96], [0, 0.82, -0.02], oak)}
          {box([1, 0.22, 0.06], [0, 0.53, -0.47], oak)}
          {pair((x) => box([0.03, 0.22, 0.96], [x * 0.485, 0.53, -0.02], oak))}
          {box([0.94, 0.012, 0.9], [0, 0.426, 0.0], stone)}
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
              {slab([1, 0.12, 0.97], [0, 0.22, 0.015], oak, 0.03)}
              {box([1, 0.72, 0.035], [0, 0.64, -0.4825], oak)}
            </>
          ) : (
            <>
              {soft([1, 0.3, 0.94], [0, 0.15, 0.03], greige, 0.04)}
              {soft([1, 1, 0.07], [0, 0.5, -0.465], greige, 0.03)}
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
          {soft([1, 1, 0.95], [0, 0.5, -0.025], oak, 0.015)}
          {box([0.95, 0.05, 0.03], [0, 0.5, 0.465], black)}
          {each([0.255, 0.745], (y) => fronts(1, y, 0.44, cream, -0.48, 0.48))}
        </>
      )
    case 'wardrobe': // floor-to-ceiling system wardrobe
    case 'cabinet': {
      const doors = kind === 'wardrobe' ? 4 : 2
      return (
        <>
          {box([1, 1, 0.96], [0, 0.5, -0.02], oak)}
          {fronts(doors, 0.36, 0.66)}
          {fronts(doors, 0.84, 0.28)}
        </>
      )
    }
    case 'vanity': // dressing table that doubles as a desk, round mirror at the back
      return (
        <>
          {slab([1, 0.03, 1], [0, 0.562, 0], oak, 0.05)}
          {box([0.9, 0.07, 0.82], [0, 0.512, 0], cream)}
          {pair((x) => pair((z) => oval([0.045, 0.55, 0.1], [x * 0.43, 0.275, z * 0.38], oak, false, 0.6)))}
          {box([0.04, 0.08, 0.03], [0, 0.6, -0.48], oak)}
          {oval([0.5, 0.02, 0.4], [0, 0.8, -0.488], oak, true)}
          {oval([0.46, 0.02, 0.36], [0, 0.8, -0.474], mirror, true)}
        </>
      )
    case 'desk': // sit-stand desk: two lifting columns on T feet
      return (
        <>
          {slab([1, 0.04, 1], [0, 0.98, 0], oak, 0.03)}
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
          {soft([0.78, 0.07, 0.74], [0, 0.415, 0.04], slate, 0.04)}
          {box([0.06, 0.5, 0.04], [0, 0.64, -0.44], white)}
          {soft([0.72, 0.4, 0.06], [0, 0.68, -0.39], grey, 0.05)}
          {soft([0.5, 0.1, 0.05], [0, 0.55, -0.345], slate, 0.02)}
          {soft([0.4, 0.1, 0.08], [0, 0.95, -0.46], slate, 0.03)}
          {pair((x) => [
            box([0.05, 0.14, 0.05], [x * 0.43, 0.5, 0], white),
            soft([0.14, 0.025, 0.36], [x * 0.43, 0.58, 0.02], slate, 0.01),
          ])}
        </>
      )
    case 'shelf': // open shelving with a pegboard upper back
      return (
        <>
          {pair((x) => box([0.04, 1, 1], [x * 0.48, 0.5, 0], oak))}
          {each([0.015, 0.25, 0.485, 0.985], (y) => box([0.92, 0.03, 1], [0, y, 0], oak))}
          {box([0.92, 0.47, 0.03], [0, 0.735, -0.485], cream)}
          {each([-0.3, -0.1, 0.1, 0.3], (x) =>
            each([0.58, 0.68, 0.78, 0.88], (y) => oval([0.025, 0.02, 0.012], [x, y, -0.468], oakDark, true)),
          )}
          {box([0.4, 0.02, 0.4], [-0.2, 0.73, -0.27], oak)}
        </>
      )
    case 'counter': // straight kitchen run, stone worktop, undermount sink and induction hob
      return (
        <>
          {box([1, 0.1, 0.86], [0, 0.05, -0.07], black)}
          {box([1, 0.82, 0.96], [0, 0.51, -0.02], oak)}
          {fronts(4, 0.51, 0.8)}
          {box([1, 0.04, 1], [0, 0.94, 0], stone)}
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
          {box([1, 0.05, 1], [0, 0.975, 0], stone)}
          {pair((x) => box([0.035, 0.95, 1], [x * 0.4825, 0.475, 0], stone))}
          {box([0.93, 0.95, 0.66], [0, 0.475, -0.16], oak)}
          {each([-0.31, 0, 0.31], (x) => box([0.3, 0.86, 0.02], [x, 0.48, -0.49], cream))}
        </>
      )
    case 'fridge': // side-by-side doors with slim vertical handles
      return (
        <>
          {soft([1, 1, 0.9], [0, 0.5, -0.05], greige, 0.01)}
          {pair((x) => [
            box([0.49, 0.96, 0.09], [x * 0.25, 0.5, 0.445], stone),
            box([0.015, 0.5, 0.01], [x * 0.035, 0.55, 0.495], steel),
          ])}
        </>
      )
    case 'washer': // front-loading washer-dryer
      return (
        <>
          {soft([1, 1, 0.91], [0, 0.5, -0.045], white, 0.015)}
          {box([0.97, 0.12, 0.04], [0, 0.9, 0.429], black)}
          {oval([0.12, 0.04, 0.09], [0.32, 0.9, 0.46], steel, true)}
          {oval([0.8, 0.065, 0.57], [0, 0.43, 0.432], steel, true)}
          {oval([0.63, 0.04, 0.45], [0, 0.43, 0.48], black, true)}
        </>
      )
    case 'toilet': // closed soft lid and a side control arm for the washlet seat
      return (
        <>
          {soft([0.92, 1, 0.27], [0, 0.5, -0.365], white, 0.03)}
          {box([0.22, 0.012, 0.1], [0, 0.994, -0.36], steel)}
          {oval([0.62, 0.36, 0.56], [0, 0.18, 0.08], white)}
          {oval([1, 0.2, 0.76], [0, 0.43, 0.12], white)}
          {oval([0.94, 0.05, 0.72], [0, 0.555, 0.12], white)}
          {box([0.07, 0.045, 0.3], [0.465, 0.59, 0.02], greige)}
        </>
      )
    case 'basin': // wall-hung vanity, vessel basin, and a mirror cabinet above
      return (
        <>
          {soft([1, 0.3, 0.96], [0, 0.15, -0.02], oak, 0.015)}
          {fronts(1, 0.15, 0.25, cream, -0.48, 0.48)}
          {box([1, 0.02, 1], [0, 0.31, 0], stone)}
          {oval([0.5, 0.07, 0.7], [0, 0.355, 0.06], white, false, 0.7)}
          {oval([0.42, 0.004, 0.58], [0, 0.391, 0.06], water)}
          {box([0.03, 0.1, 0.05], [0, 0.37, -0.42], black)}
          {box([0.03, 0.014, 0.22], [0, 0.427, -0.33], black)}
          {box([0.9, 0.45, 0.28], [0, 0.775, -0.36], oak)}
          {box([0.88, 0.43, 0.01], [0, 0.775, -0.215], mirror)}
        </>
      )
    case 'bathtub': // freestanding oval tub
      return (
        <>
          {oval([1, 1, 1], [0, 0.5, 0], white, false, 0.82)}
          {oval([0.88, 0.012, 0.86], [0, 0.996, 0], water)}
          {oval([0.05, 0.012, 0.08], [0, 0.998, 0.3], steel)}
        </>
      )
    case 'shower': // walk-in enclosure: clear glass, matte black frame and rain head
      return (
        <>
          {box([1, 0.04, 1], [0, 0.02, 0], stone)}
          {oval([0.13, 0.008, 0.13], [0, 0.044, 0], black)}
          {pair((x) => [
            box([0.03, 1, 0.03], [x * 0.485, 0.5, -0.485], black),
            box([0.03, 1, 0.03], [x * 0.485, 0.5, 0.485], black),
            glass([0.015, 0.94, 0.94], [x * 0.49, 0.51, 0]),
          ])}
          {box([1, 0.02, 0.03], [0, 0.99, 0.485], black)}
          {glass([0.5, 0.94, 0.015], [-0.235, 0.51, 0.49])}
          {box([0.03, 0.72, 0.03], [0, 0.62, -0.46], black)}
          {box([0.03, 0.02, 0.36], [0, 0.97, -0.29], black)}
          {oval([0.26, 0.02, 0.26], [0, 0.95, -0.1], black)}
        </>
      )
    case 'shoe': // wall-hung entry unit: tall shoe cabinet beside a bench niche with hooks
      return (
        <>
          {box([0.67, 1, 0.96], [-0.165, 0.5, -0.02], oak)}
          {fronts(2, 0.5, 0.98, cream, -0.5, 0.17)}
          {box([0.33, 0.13, 1], [0.335, 0.065, 0], oak)}
          {soft([0.31, 0.025, 0.9], [0.335, 0.1425, 0.03], linen, 0.01)}
          {box([0.33, 0.45, 0.03], [0.335, 0.355, -0.485], cream)}
          {each([0.27, 0.4], (x) => oval([0.03, 0.06, 0.012], [x, 0.5, -0.44], oakDark, true))}
          {box([0.33, 0.42, 0.96], [0.335, 0.79, -0.02], oak)}
          {fronts(1, 0.79, 0.4, cream, 0.17, 0.5)}
        </>
      )
    case 'lamp':
      return (
        <>
          {oval([0.65, 0.04, 0.65], [0, 0.02, 0], black)}
          {box([0.05, 0.8, 0.05], [0, 0.4, 0], black)}
          {oval([1, 0.24, 1], [0, 0.88, 0], cream, false, 0.56)}
        </>
      )
    default:
      return box([1, 1, 1], [0, 0.5, 0], oak)
  }
}

export default function FurnitureModel({ item, selected }: { item: FurnitureInstance; selected: boolean }) {
  const kind = usePrimitive(item.catalogId)
  const real: Triple = [item.size.w / 1000, item.size.h / 1000, item.size.d / 1000]
  return (
    <group
      userData={{ itemId: item.id }}
      position={[item.at.x / 1000, (item.elevation ?? 0) / 1000, item.at.y / 1000]}
      rotation-y={(-item.rotation * Math.PI) / 180}
      scale={real}
    >
      <Parts kind={kind} real={real} />
      {selected && (
        <mesh position={[0, 0.5, 0]}>
          <boxGeometry args={[1.01, 1.01, 1.01]} />
          <meshBasicMaterial transparent opacity={0.28} color="#ff9b39" depthWrite={false} />
        </mesh>
      )}
    </group>
  )
}
