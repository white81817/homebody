import { lazy, Suspense, useState, useEffect } from 'react'
import { NavLink, useBlocker } from 'react-router-dom'
import { Box, PanelsTopLeft, Scan, Undo2, Redo2, Cloud } from 'lucide-react'
import { deriveRooms } from './lib/plan/derive'
import { outputIssues } from './lib/plan/issues'
import { download } from './lib/api'
import { Autosave, type SaveState } from './lib/autosave'
import type { PlanV1, ProjectResponse } from './lib/plan/types.gen'
import Editor from './Editor'
import Sheets from './Sheets'
import { STAMP } from './lib/elevation/svg'

const Viewer = lazy(() => import('./Viewer'))
export type Tools = {
  plan: PlanV1
  commit: (p: PlanV1) => void
  selection: string
  select: (id: string) => void
}
export default function Workspace({
  initial,
  dirty,
  view,
}: {
  initial: ProjectResponse
  dirty: boolean
  view: string
}) {
  const [plan, setPlan] = useState(() => deriveRooms(initial.plan).plan)
  const [past, setPast] = useState<PlanV1[]>([])
  const [future, setFuture] = useState<PlanV1[]>([])
  const [selection, select] = useState('')
  const [state, setState] = useState<SaveState>({ status: 'saved' })
  const [save] = useState(() => new Autosave(initial.version, setState))
  useBlocker(
    ({ nextLocation }) =>
      save.dirty &&
      !nextLocation.pathname.startsWith('/p/' + plan.id + '/') &&
      !confirm('尚有變更未儲存，確定要離開？'),
  )
  useEffect(() => {
    if (dirty) {
      save.queue(initial.plan)
      void save.flush()
    }
    function warn(e: BeforeUnloadEvent) {
      if (save.dirty) {
        e.preventDefault()
        e.returnValue = true
      }
    }
    window.addEventListener('beforeunload', warn)
    return () => {
      window.removeEventListener('beforeunload', warn)
      if (save.dirty) void save.flush()
    }
  }, [dirty, save, initial])
  function commit(next: PlanV1) {
    if (next === plan) return
    setPast([...past.slice(-59), plan])
    setFuture([])
    setPlan(next)
    save.queue(next)
  }
  function undo(redo = false) {
    const stack = redo ? future : past
    if (!stack.length) return
    const next = stack[stack.length - 1]
    setPast(redo ? [...past, plan] : past.slice(0, -1))
    setFuture(redo ? future.slice(0, -1) : [...future, plan])
    setPlan(next)
    save.queue(next)
  }
  const tools = { plan, commit, selection, select }
  const issues = outputIssues(plan)
  const root = '/p/' + plan.id + '/'
  const blocked = !!issues.length || !plan.rooms?.length
  return (
    <main className="workspace">
      <header>
        <a className="brand" href="/" title="返回專案">
          <img width="32" src="/favicon.svg" />
        </a>
        <strong title={plan.name}>{plan.name}</strong>
        <nav>
          <NavLink to={root + 'edit'}>
            <Scan />
            平面校正
          </NavLink>
          <NavLink to={root + '3d'}>
            <Box />
            3D 空間
          </NavLink>
          <NavLink to={root + 'elevations'}>
            <PanelsTopLeft />
            立面圖
          </NavLink>
        </nav>
        <div className="row">
          <button title="復原" disabled={!past.length} onClick={() => undo()}>
            <Undo2 />
          </button>
          <button title="重做" disabled={!future.length} onClick={() => undo(true)}>
            <Redo2 />
          </button>
          <button
            className="save"
            disabled={state.status !== 'pending' && state.status !== 'failed'}
            onClick={() => save.flush()}
          >
            {state.status === 'saved' && <Cloud />}
            {
              {
                saved: '已儲存',
                saving: '儲存中',
                pending: '立即儲存',
                failed: '重試儲存',
                conflict: '版本衝突',
              }[state.status]
            }
          </button>
        </div>
      </header>
      {state.error && (
        <div role="alert">
          {state.error}{' '}
          <button
            onClick={() => download(plan.name + '.json', JSON.stringify(plan, null, 2), 'application/json')}
          >
            下載草稿
          </button>
          {state.status === 'conflict' && <button onClick={() => location.reload()}>重新載入</button>}
        </div>
      )}
      {view === 'edit' ? (
        <Editor {...tools} issues={issues} />
      ) : blocked ? (
        <section className="card">
          <h2>請先完成校正</h2>
          {issues.map((i, n) => (
            <p key={n}>{i.message}</p>
          ))}
          <NavLink to={root + 'edit'}>回到平面校正</NavLink>
        </section>
      ) : view === '3d' ? (
        <Suspense fallback={<p>建立 3D 空間中…</p>}>
          <Viewer {...tools} />
        </Suspense>
      ) : (
        <Sheets plan={plan} />
      )}
      <footer>
        <span>
          {plan.scan?.approximate ? '概略掃描 ' : plan.scan ? '掃描匯入 ' : ''}
          {plan.rooms?.length} 個空間 · {plan.walls?.length} 面牆 · {plan.openings?.length} 個門窗
        </span>
        <span>{STAMP} ｜ 單位 mm</span>
      </footer>
    </main>
  )
}
