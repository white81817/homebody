import Shortcuts, { mac } from './Shortcuts'
import BrandLabel from './BrandLabel'
import PlannerDrawer from './PlannerDrawer'
import { auditPlan } from './SpatialAudit'
import { useMemo, useState, useEffect } from 'react'
import { NavLink, useBlocker } from 'react-router-dom'
import { Box, PanelsTopLeft, Scan, Undo2, Redo2, Cloud } from 'lucide-react'
import { deriveRooms } from './lib/plan/derive'
import { outputIssues } from './lib/plan/issues'
import { download } from './lib/api'
import { Autosave, type SaveState } from './lib/autosave'
import type { PlanV1, ProjectResponse, ReconstructionConfig } from './lib/plan/types.gen'
import Editor from './Editor'
import Sheets from './Sheets'
import { STAMP } from './lib/elevation/svg'
import ModelView from './ModelView'
import { Balance } from './Billing'

export type Tools = {
  plan: PlanV1
  commit: (p: PlanV1) => void
  selection: string
  select: (id: string) => void
}
export default function Workspace({
  initial,
  reconstruction,
  dirty,
  view,
}: {
  initial: ProjectResponse
  reconstruction: ReconstructionConfig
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
  const [planner, showPlanner] = useState(false)
  const audit = useMemo(() => auditPlan(plan), [plan])
  const tools = { plan, commit, selection, select }
  const issues = outputIssues(plan)
  const root = '/p/' + plan.id + '/'
  const blocked = !!issues.length || !plan.rooms?.length
  const blockedCard = blocked ? (
    <section className="card">
      <h2>請先完成校正</h2>
      {!plan.walls?.length && !plan.rooms?.length && <p>平面圖為空，請先畫牆並儲存。</p>}
      {issues.map((i, n) => (
        <p key={n}>{i.message}</p>
      ))}
      <NavLink to={root + 'edit'}>回到平面校正</NavLink>
    </section>
  ) : null
  return (
    <main className="workspace">
      <header>
        <a className="brand" href="/" title="返回專案">
          <BrandLabel reverse />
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
          <button className="planner-launch" onClick={() => showPlanner(true)}>
            AI 空間規劃師
            <small className={audit.issueCount ? 'attention' : ''}>
              {audit.issueCount ? audit.issueCount + ' 項動線提醒' : '健檢良好'}
            </small>
          </button>
          <Shortcuts tools={{ ...tools, undo }} flush={() => save.flush()} saved={state.status === 'saved'} />
          <button title={mac ? '復原 (⌘Z)' : '復原 (Ctrl+Z)'} disabled={!past.length} onClick={() => undo()}>
            <Undo2 />
          </button>
          <button
            title={mac ? '重做 (⇧⌘Z)' : '重做 (Ctrl+Y)'}
            disabled={!future.length}
            onClick={() => undo(true)}
          >
            <Redo2 />
          </button>
          <button
            className="save"
            title={mac ? '儲存 (⌘S)' : '儲存 (Ctrl+S)'}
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
      <PlannerDrawer {...tools} audit={audit} open={planner} close={() => showPlanner(false)} />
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
        <Editor
          {...tools}
          issues={issues}
          savedVersion={state.status === 'saved' && !save.dirty ? save.savedVersion : undefined}
        />
      ) : view === '3d' ? (
        <ModelView
          tools={tools}
          enabled={reconstruction.enabled}
          saved={state.status === 'saved' && !save.dirty}
          version={save.savedVersion}
          blocked={blockedCard}
        />
      ) : blocked ? (
        blockedCard
      ) : (
        <Sheets plan={plan} />
      )}
      <footer>
        <span>
          {plan.scan?.approximate ? '概略掃描 ' : plan.scan ? '掃描匯入 ' : ''}
          {plan.rooms?.length} 個空間 · {plan.walls?.length} 面牆 · {plan.openings?.length} 個門窗
        </span>
        <Balance />
        <span>{STAMP} ｜ 單位 mm</span>
      </footer>
    </main>
  )
}
