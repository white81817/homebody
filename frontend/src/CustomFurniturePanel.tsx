import { useCallback, useEffect, useState } from 'react'
import { Plus, Trash2 } from 'lucide-react'
import { api, message } from './lib/api'
import type { CustomFurnitureItem as Item, CatalogItem } from './lib/plan/types.gen'
import PhotoTo3DModal from './PhotoTo3DModal'
import './photo3d.css'

function catalog(item: Item): CatalogItem {
  return {
    ...item,
    slug: item.id,
    nameOriginal: item.nameZh,
    styleTags: [],
    currency: 'TWD',
    model: { kind: 'parametric', primitive: 'box' },
    source: 'photo3d',
    externalId: item.id,
    updatedAt: item.createdAt,
  }
}
function Thumb({ project, id }: { project: string; id: string }) {
  const [src, set] = useState('')
  useEffect(() => {
    let active = true
    let url = ''
    api
      .customFurnitureThumbUrl(project, id)
      .then((u) => {
        if (active) {
          url = u
          set(u)
        } else URL.revokeObjectURL(u)
      })
      .catch(() => {})
    return () => {
      active = false
      if (url) URL.revokeObjectURL(url)
    }
  }, [project, id])
  return src ? <img src={src} width="48" height="48" alt="" /> : null
}
export default function CustomFurniturePanel({
  projectId,
  place,
  drag,
}: {
  projectId: string
  place: (c: CatalogItem) => void
  drag: (c: CatalogItem | null) => void
}) {
  const [items, set] = useState<Item[]>([])
  const [enabled, enable] = useState<boolean>()
  const [modal, open] = useState(false)
  const [error, fail] = useState('')
  useEffect(() => {
    let active = true
    Promise.all([api.photo3dConfig(), api.listCustomFurniture(projectId)])
      .then(([config, list]) => {
        if (active) {
          enable(config.enabled)
          set(list)
        }
      })
      .catch((e) => fail(message(e)))
    return () => {
      active = false
    }
  }, [projectId])
  const add = useCallback((item: Item) => set((old) => [item, ...old.filter((x) => x.id !== item.id)]), [])
  async function remove(item: Item) {
    if (!confirm('確定刪除「' + item.nameZh + '」？已放入空間的模型將改以方塊顯示。')) return
    try {
      await api.deleteCustomFurniture(projectId, item.id)
      const { forgetModel } = await import('./CustomGlbModel')
      forgetModel(projectId, item.id)
      set((old) => old.filter((i) => i.id !== item.id))
    } catch (e) {
      fail(message(e))
    }
  }
  return (
    <div className="photo-panel">
      <button className="photo-action" disabled={!enabled} onClick={() => open(true)}>
        照片轉 3D 家具
      </button>
      {enabled === false && <p>此功能尚未啟用</p>}
      {error && <p role="alert">{error}</p>}
      {items.length > 0 && <p>拖到平面圖或按 ＋ 放入空間。尺寸為寬 × 深 × 高（毫米）。</p>}
      {items.map((item) => (
        <article
          key={item.id}
          draggable
          onDragStart={(e) => {
            drag(catalog(item))
            e.dataTransfer.setData('text/plain', item.id)
          }}
          onDragEnd={() => drag(null)}
        >
          <button title={'放入 ' + item.nameZh} onClick={() => place(catalog(item))}>
            <Plus />
          </button>
          <button title={'刪除 ' + item.nameZh} onClick={() => remove(item)}>
            <Trash2 size={16} />
          </button>
          <Thumb project={projectId} id={item.id} />
          <strong>{item.nameZh}</strong>
          <div>
            {item.widthMm} × {item.depthMm} × {item.heightMm}
          </div>
        </article>
      ))}
      {modal && (
        <PhotoTo3DModal
          projectId={projectId}
          close={() => open(false)}
          done={add}
          place={(item) => place(catalog(item))}
        />
      )}
    </div>
  )
}
