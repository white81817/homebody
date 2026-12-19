import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CatalogItem, ParametricModel } from '../plan/types.gen'

export type Primitive =
  | ParametricModel['primitive']
  | 'threeSeat'
  | 'singleBed'
  | 'stoneTable'
  | 'fourSeat'
  | 'curvedSofa'
  | 'moduleSeat'
  | 'leftChaise'
  | 'ottoman'
  | 'roundTop'
  | 'longCoffee'
  | 'nested'
  | 'floorTv'
  | 'display'
  | 'extended'
  | 'woodChair'
  | 'woodBench'
  | 'windowSeat'
  | 'twoDoors'
  | 'threeDoors'
  | 'fourDoors'
  | 'sliding'
  | 'openCloset'
  | 'cornerCloset'
  | 'writingDesk'
  | 'cornerDesk'
  | 'mobile'
  | 'cornerCounter'
  | 'prepIsland'
  | 'singleFridge'
  | 'doubleFridge'
  | 'fourFridge'
  | 'topLoad'
  | 'robot'
  | 'waterCooler'
  | 'ac'
  | 'twoPiece'
  | 'doubleSink'
  | 'pedestal'
  | 'linearShower'
  | 'insetTub'
  | 'lowShoe'
  | 'mirrorCabinet'

export function primitiveFor(model: CatalogItem['model']): Primitive {
  if (model.kind !== 'parametric') return 'box'
  const p = model.params ?? {}
  switch (model.primitive) {
    case 'sofa':
      if (p.shape === 'curved') return 'curvedSofa'
      if (p.seats === 4) return 'fourSeat'
      if (p.seats === 3) return 'threeSeat'
      if (p.seats === 1) return 'moduleSeat'
      break
    case 'sectional':
      if (p.chaise === 'left') return 'leftChaise'
      break
    case 'bed':
      if (p.pillows === 1) return 'singleBed'
      break
    case 'coffee':
      if (p.shape === 'round') return 'roundTop'
      if (p.shape === 'rect') return 'longCoffee'
      if (p.shape === 'nest') return 'nested'
      break
    case 'table':
      if (p.shape === 'round') return 'roundTop'
      if (p.extend) return 'extended'
      if (p.top === 'stone') return 'stoneTable'
      break
    case 'tv':
      if (p.floor) return 'floorTv'
      break
    case 'bookshelf':
      if (p.glass) return 'display'
      break
    case 'chair':
      if (p.wood) return 'woodChair'
      break
    case 'bench':
      if (p.round) return 'ottoman'
      if (p.wood) return 'woodBench'
      if (p.storage) return 'windowSeat'
      break
    case 'wardrobe':
      if (p.corner) return 'cornerCloset'
      if (p.sliding) return 'sliding'
      if (p.open) return 'openCloset'
      if (p.doors === 2) return 'twoDoors'
      if (p.doors === 3) return 'threeDoors'
      if (p.doors === 4) return 'fourDoors'
      break
    case 'desk':
      if (p.corner) return 'cornerDesk'
      if (p.fixed) return 'writingDesk'
      break
    case 'dresser':
      if (p.mobile) return 'mobile'
      break
    case 'counter':
      if (p.corner) return 'cornerCounter'
      break
    case 'island':
      if (p.prep) return 'prepIsland'
      break
    case 'fridge':
      if (p.doors === 1) return 'singleFridge'
      if (p.doors === 2) return 'doubleFridge'
      if (p.doors === 4) return 'fourFridge'
      break
    case 'washer':
      if (p.top_load) return 'topLoad'
      break
    case 'appliance':
      if (p.type === 'robot') return 'robot'
      if (p.type === 'water') return 'waterCooler'
      if (p.type === 'ac') return 'ac'
      break
    case 'toilet':
      if (p.tank) return 'twoPiece'
      break
    case 'sink_cabinet':
      if (p.double) return 'doubleSink'
      if (p.pedestal) return 'pedestal'
      break
    case 'shower':
      if (p.linear) return 'linearShower'
      break
    case 'bathtub':
      if (p.inset) return 'insetTub'
      break
    case 'shoe':
      if (p.low) return 'lowShoe'
      break
    case 'mirror':
      if (p.cabinet) return 'mirrorCabinet'
      break
  }
  return model.primitive
}

// Multiple chairs and the different views share one lookup. Dimensions always come from the plan.
const models = new Map<string, Promise<Primitive>>()
export function usePrimitive(id: string) {
  const [kind, setKind] = useState<Primitive>('box')
  useEffect(() => {
    if (id.startsWith('custom_')) return
    let active = true
    let lookup = models.get(id)
    if (!lookup) {
      lookup = api
        .item(id)
        .then(({ model }) => primitiveFor(model))
        .catch(() => {
          models.delete(id)
          return 'box' as const
        })
      models.set(id, lookup)
    }
    lookup.then((value) => {
      if (active) setKind(value)
    })
    return () => {
      active = false
    }
  }, [id])
  return kind
}
