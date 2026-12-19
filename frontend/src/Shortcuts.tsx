import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import type { Tools } from './Workspace'
import { shortcut } from './lib/shortcuts'
import { angle, replaceItem } from './lib/furniture/snap'
import { deleteWall, deleteOpening } from './lib/plan/edit'

export const mac = /Mac/i.test(navigator.platform || navigator.userAgent)
const mod = mac ? '⌘' : 'Ctrl'
const groups: [string, string[][]][] = [
  [
    '視圖切換',
    [
      ['切換至平面校正', '1'],
      ['切換至 3D 空間', '2'],
      ['切換至立面圖', '3'],
    ],
  ],
  [
    '物件操作',
    [
      ['順時針旋轉 15°', 'R'],
      ['逆時針旋轉 15°', '⇧', 'R'],
      ['複製家具', mod, 'D'],
      ['微移家具 50 mm', '← ↑ ↓ →'],
      ['移動家具 250 mm', '⇧', '方向鍵'],
      ['刪除家具、牆或門窗', 'Delete / Backspace'],
    ],
  ],
  [
    '編輯與檔案',
    [
      ['復原', mod, 'Z'],
      ['重做', '⇧', mod, 'Z'],
      ['重做', 'Ctrl', 'Y'],
      ['儲存', mod, 'S'],
    ],
  ],
  [
    '視角與說明',
    [
      ['暫時平移平面', '按住 Space 拖曳'],
      ['平面放大', '+ / ='],
      ['平面縮小', '−'],
      ['符合畫面或重設視角', '0'],
      ['取消操作或關閉說明', 'Esc'],
      ['切換快捷鍵說明', '?'],
    ],
  ],
]
export default function Shortcuts({
  tools,
  flush,
  saved,
}: {
  tools: Tools & { undo: (redo: boolean) => void }
  flush: () => Promise<void>
  saved: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const navigate = useNavigate()
  const [notice, show] = useState(false)
  useEffect(() => {
    if (!notice) return
    const timer = setTimeout(() => show(false), 1400)
    return () => clearTimeout(timer)
  }, [notice])
  useEffect(() => {
    function key(e: KeyboardEvent) {
      const panel = dialog.current!
      const target = e.target instanceof HTMLElement ? e.target : null
      const action = shortcut(e, {
        mac,
        editable: !!target?.closest('input,textarea,select') || target?.isContentEditable,
        viewer: !!document.querySelector('[data-walking]'),
        walking: !!document.querySelector('[data-walking=true]'),
        help: panel.open,
        modal: !!document.querySelector('dialog[open]:not(.keys)'),
      })
      if (!action || e.defaultPrevented) return
      const { plan, selection: id, select, commit } = tools
      const f = plan.furniture?.find((x) => x.id === id)
      if (['nudge', 'largeNudge', 'duplicate', 'leftRotate', 'rightRotate'].includes(action) && !f) return
      e.preventDefault()
      switch (action) {
        case 'help':
          if (!e.repeat) {
            if (panel.open) panel.close()
            else panel.showModal()
          }
          return
        case 'blur':
          target?.blur()
          return
        case 'save':
          void flush()
          show(true)
          return
        case 'undo':
        case 'redo':
          tools.undo(action === 'redo')
          return
        case 'edit':
        case '3d':
        case 'elevations':
          void navigate('/p/' + plan.id + '/' + action)
          return
        case 'cancel':
        case 'fit':
        case 'zoomIn':
        case 'zoomOut':
          if (action === 'cancel') select('')
          window.dispatchEvent(new CustomEvent('homebody:view-command', { detail: action }))
          return
        case 'delete':
          if (f)
            commit({
              ...plan,
              furniture: plan.furniture?.filter((x) => x.id !== id),
            })
          else if (plan.walls?.some((x) => x.id === id)) commit(deleteWall(plan, id))
          else if (plan.openings?.some((x) => x.id === id)) commit(deleteOpening(plan, id))
          else return
          select('')
          return
      }
      if (!f) return
      const { x, y } = f.at
      if (action === 'duplicate') {
        const clone = {
          ...f,
          id: 'f' + crypto.randomUUID(),
          at: { x: x + 200, y: y + 200 },
        }
        commit({ ...plan, furniture: [...(plan.furniture ?? []), clone] })
        select(clone.id)
      } else if (action === 'rightRotate' || action === 'leftRotate') {
        commit(
          replaceItem(plan, {
            ...f,
            rotation: angle(f.rotation + (action === 'rightRotate' ? 15 : -15)),
          }),
        )
      } else {
        const step = action === 'largeNudge' ? 250 : 50
        const k = e.key.toLowerCase()
        commit(
          replaceItem(plan, {
            ...f,
            at: {
              x: x + (k === 'arrowleft' ? -step : k === 'arrowright' ? step : 0),
              y: y + (k === 'arrowup' ? -step : k === 'arrowdown' ? step : 0),
            },
          }),
        )
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })
  return (
    <>
      <button className="keyButton" onClick={() => dialog.current?.showModal()}>
        快捷鍵 ?
      </button>
      {notice && saved && (
        <span className="saveNotice" role="status">
          已儲存
        </span>
      )}
      <dialog
        className="keys"
        aria-modal="true"
        aria-labelledby="keyTitle"
        ref={dialog}
        onClick={(e) => {
          if (e.target === e.currentTarget) e.currentTarget.close()
        }}
      >
        <div>
          <div className="keyTitle">
            <h2 id="keyTitle">鍵盤快捷鍵</h2>
            <button aria-label="關閉" onClick={() => dialog.current?.close()}>
              ×
            </button>
          </div>
          <div className="keyGroups">
            {groups.map(([title, rows]) => (
              <section key={title}>
                <h3>{title}</h3>
                {rows.map(([label, ...keys]) => (
                  <p key={label + keys.join()}>
                    {label}
                    <span>
                      {keys.map((k) => (
                        <kbd key={k}>{k}</kbd>
                      ))}
                    </span>
                  </p>
                ))}
              </section>
            ))}
          </div>
        </div>
      </dialog>
    </>
  )
}
