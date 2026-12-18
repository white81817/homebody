import { useEffect, useMemo } from 'react'
import { useFrame } from '@react-three/fiber'
import {
  BoxGeometry,
  CanvasTexture,
  CylinderGeometry,
  FrontSide,
  Group,
  Mesh,
  MeshStandardMaterial,
  PlaneGeometry,
  RepeatWrapping,
  Shape,
  ShapeGeometry,
  SRGBColorSpace,
  Vector2,
} from 'three'
import { finishes } from '../../StylePresets'
import type { Room } from '../plan/types.gen'
import type { Space } from '../plan/space'
import { pt } from '../plan/derive'
import { add, sub, dot, rightNormal, scale } from '../plan/geom'

function surface(id: string, base: string) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 512
  const ctx = canvas.getContext('2d')!
  let seed = 31
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647
  ctx.fillStyle = base
  ctx.fillRect(0, 0, 512, 512)
  ctx.strokeStyle = '#38211766'
  function plank(x: number, y: number, w: number, h: number) {
    ctx.fillStyle = base
    ctx.fillRect(x, y, w, h)
    ctx.fillStyle = `rgba(74,39,17,${rand() * 0.19})`
    ctx.fillRect(x, y, w, h)
    ctx.strokeRect(x, y, w, h)
    ctx.fillStyle = '#53280916'
    for (let i = 0; i < 48; i++) ctx.fillRect(x + rand() * w * 0.6, y + rand() * h, rand() * w * 0.4, 0.8)
  }
  if (id === 'herringbone') {
    // Perpendicular 4:1 boards, repeated on a diagonal lattice.
    ctx.translate(256, 256)
    ctx.rotate(Math.PI / 4)
    for (let i = -16; i < 16; i++)
      for (let j = -5; j < 6; j++) {
        const x = i * 32 + j * 128,
          y = i * 32 - j * 128
        plank(x, y, 128, 32)
        ctx.save()
        ctx.translate(x + 160, y - 96)
        ctx.rotate(Math.PI / 2)
        plank(0, 0, 128, 32)
        ctx.restore()
      }
  } else if (id.startsWith('wood_')) {
    for (let i = 0; i < 16; i++) for (let j = -1; j < 2; j++) plank(j * 512 + (i % 3) * 170, i * 32, 512, 32)
  } else if (id === 'tile_beige') {
    ctx.lineWidth = 3
    ctx.strokeRect(0, 0, 512, 512)
  } else if (id === 'terrazzo') {
    for (let i = 0; i < 4500; i++) {
      ctx.fillStyle = ['#fffaf0', '#857973', '#b89b85', '#aaa695'][i % 4]
      ctx.beginPath()
      ctx.ellipse(
        rand() * 512,
        rand() * 512,
        1 + rand() * 5,
        1 + rand() * 2,
        rand() * Math.PI,
        0,
        Math.PI * 2,
      )
      ctx.fill()
    }
  } else if (id === 'stone_slab') {
    for (let i = 0; i < 14; i++) {
      ctx.beginPath()
      let y = rand() * 600 - 200
      ctx.moveTo(0, y)
      for (let x = 4; x <= 512; x += 4) ctx.lineTo(x, (y += rand() * 10 - 3))
      ctx.stroke()
    }
  } else if (id === 'system_cabinet') {
    ctx.lineWidth = 3
    for (let i = 0; i < 4; i++) {
      ctx.strokeRect(128 * i, 0, 128, 512)
      ctx.fillStyle = '#72543a'
      ctx.fillRect(128 * i + 110, 270, 4, 56)
    }
    ctx.fillRect(128, 146, 256, 130)
    ctx.fillStyle = '#ffdfa3'
    ctx.fillRect(128, 146, 256, 6)
  } else if (id === 'slat_wood') {
    for (let i = 0; i < 512; i += 16) {
      ctx.fillStyle = '#533725'
      ctx.fillRect(i, 0, 5, 512)
      ctx.fillStyle = '#e5bc8b'
      ctx.fillRect(i + 5, 0, 2, 512)
    }
  }
  const map = new CanvasTexture(canvas)
  map.colorSpace = SRGBColorSpace
  map.wrapS = map.wrapT = RepeatWrapping
  const repeat = id === 'tile_beige' ? 1 : 1 / 2.56
  map.repeat.set(repeat, repeat)
  return map
}

function build(room: Room, space: Space, height: number, cut: boolean) {
  const root = new Group(),
    ceiling = new Group()
  ceiling.name = 'room-ceiling'
  root.add(ceiling)
  const points = room.polygon.map((p) => new Vector2(p.x / 1000, p.y / 1000))
  const { wall, floor, ceiling: kind } = room.finishes ?? {}
  const material = (color: string) => new MeshStandardMaterial({ color, side: FrontSide })
  if (floor) {
    const map = surface(floor, finishes.floor.find((v) => v.id === floor)!.color)
    const slab = new Mesh(
      new ShapeGeometry(new Shape(points.map((p) => new Vector2(p.x, -p.y)))),
      new MeshStandardMaterial({ map, roughness: 0.73 }),
    )
    slab.rotation.x = -Math.PI / 2
    slab.position.y = 0.001
    root.add(slab)
  }
  if (kind) {
    const lid = new Mesh(
      new ShapeGeometry(new Shape(points)),
      material(kind === 'exposed' ? '#aba79f' : '#fffaf3'),
    )
    lid.rotation.x = Math.PI / 2
    ceiling.add(lid)
    ceiling.position.y = height
    if (kind === 'wood_slat' || kind === 'exposed') {
      const pipe = kind === 'exposed',
        finish = material(pipe ? '#393d42' : '#b57f51')
      const ys = points.map((p) => p.y)
      for (let z = Math.min(...ys) + 0.1; z < Math.max(...ys); z += pipe ? 0.72 : 0.19) {
        const xs = points
          .flatMap((a, i) => {
            const b = points[(i + 1) % points.length]
            return a.y > z !== b.y > z ? [a.x + ((z - a.y) * (b.x - a.x)) / (b.y - a.y)] : []
          })
          .sort((a, b) => a - b)
        for (let i = 1; i < xs.length; i += 2) {
          const length = xs[i] - xs[i - 1]
          const rib = new Mesh(
            pipe ? new CylinderGeometry(0.036, 0.036, length, 16) : new BoxGeometry(length, 0.11, 0.07),
            finish,
          )
          if (pipe) rib.rotation.z = Math.PI / 2
          rib.position.set(xs[i] - length / 2, -0.055, z)
          ceiling.add(rib)
        }
      }
    }
  }
  const paint = wall ? material(finishes.wall.find((v) => v.id === wall)!.color) : undefined
  if (paint && wall && !wall.startsWith('paint') && wall !== 'sage_accent') {
    paint.map = surface(wall, paint.color.getStyle())
    paint.color.set('white')
  }
  points.forEach((a, i) => {
    const b = points[(i + 1) % points.length],
      length = a.distanceTo(b)
    const angle = -Math.atan2(b.y - a.y, b.x - a.x)
    if (kind === 'curved' || kind === 'indirect_light') {
      const trim = new Group()
      trim.position.set((a.x + b.x) / 2, 0, (a.y + b.y) / 2)
      trim.rotation.y = angle
      ceiling.add(trim)
      if (kind === 'curved') {
        const arc = new Mesh(
          new CylinderGeometry(0.25, 0.25, length, 24, 1, true, Math.PI, Math.PI / 2).scale(-1, 1, 1),
          material('#fff9ef'),
        )
        // Mirroring the quarter cylinder reverses winding. Match the normals
        // to the inward-facing surface for lighting from the room.
        const normals = arc.geometry.attributes.normal
        for (let j = 0; j < normals.count; j++)
          normals.setXYZ(j, -normals.getX(j), -normals.getY(j), -normals.getZ(j))
        arc.rotation.z = Math.PI / 2
        arc.position.set(0, -0.25, 0.25)
        trim.add(arc)
      } else {
        const tray = new Mesh(new BoxGeometry(length, 0.14, 0.34), material('#fff9ef'))
        tray.position.set(0, -0.07, 0.17)
        const light = new Mesh(
          new BoxGeometry(length, 0.044, 0.025),
          new MeshStandardMaterial({ emissive: '#ffcf85', emissiveIntensity: 2 }),
        )
        light.position.set(0, -0.04, 0.35)
        trim.add(tray, light)
      }
    }
    const edge = room.edges?.[i]
    if (!edge || !paint) return
    for (const block of space.blocks) {
      if (block.wall.id !== edge.wallId || block.kind !== 'solid') continue
      const h = (Math.min(cut ? 1200 : Infinity, block.top) - block.bottom) / 1000
      const project = (j: number) => dot(sub(pt(room.polygon[j]), block.center), block.axis)
      const x = project(i),
        y = project((i + 1) % points.length)
      const lo = Math.max(-block.width / 2, Math.min(x, y)),
        hi = Math.min(block.width / 2, Math.max(x, y))
      if (h <= 0 || hi <= lo) continue
      const center = add(block.center, scale(block.axis, (lo + hi) / 2))
      const pos = add(
        center,
        scale(rightNormal(block.axis), (edge.side === 'right' ? 1 : -1) * (block.wall.thickness / 2 + 2)),
      )
      const geo = new PlaneGeometry((hi - lo) / 1000, h)
      const uv = geo.attributes.uv
      for (let j = 0; j < uv.count; j++)
        uv.setXY(
          j,
          geo.attributes.position.getX(j) + ((x < y ? 1 : -1) * ((lo + hi) / 2 - x)) / 1000,
          block.bottom / 1000 + uv.getY(j) * h,
        )
      const panel = new Mesh(geo, paint)
      panel.position.set(pos[0] / 1000, block.bottom / 1000 + h / 2, pos[1] / 1000)
      panel.rotation.y = angle
      root.add(panel)
    }
  })
  return { root, ceiling }
}
export function useFinishes(room: Room, space: Space, height: number, cut: boolean) {
  const { root, ceiling } = useMemo(() => build(room, space, height, cut), [room, space, height, cut])
  useFrame(({ camera }) => {
    ceiling.visible = camera.position.y < height
  })
  useEffect(
    () => () =>
      root.traverse((obj) => {
        if (obj instanceof Mesh) {
          obj.geometry.dispose()
          obj.material.map?.dispose()
          obj.material.dispose()
        }
      }),
    [root],
  )
  return root
}
