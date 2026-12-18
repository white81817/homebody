import { useEffect, useState } from 'react'
import { api } from '../api'
import type { CatalogItem, ParametricModel } from '../plan/types.gen'

export type Primitive = ParametricModel['primitive'] | 'threeSeat' | 'singleBed' | 'stoneTable'

export function primitiveFor(model: CatalogItem['model']): Primitive {
  if (model.kind !== 'parametric') return 'box'
  if (model.primitive === 'sofa' && model.params?.seats === 3) return 'threeSeat'
  if (model.primitive === 'bed' && model.params?.pillows === 1) return 'singleBed'
  if (model.primitive === 'table' && model.params?.top === 'stone') return 'stoneTable'
  return model.primitive
}

// Multiple chairs and the different views share one lookup. Dimensions always come from the plan.
const models = new Map<string, Promise<Primitive>>()
export function usePrimitive(id: string) {
  const [kind, setKind] = useState<Primitive>('box')
  useEffect(() => {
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
