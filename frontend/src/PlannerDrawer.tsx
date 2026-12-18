import { useEffect, useRef, useState } from 'react'
import { X, Send, ChevronRight } from 'lucide-react'
import { api, message, type PlannerTurn, type PlannerProposal } from './lib/api'
import type { AuditResult } from './SpatialAudit'
import type { Tools } from './Workspace'
import './planner.css'

const presets = [
  '兩大一小親子宅（大鞋櫃＋寬敞客廳）',
  '兩人簡約北歐宅（次臥改書房）',
  '高收納機能宅（補滿系統收納）',
  '客廳走道留寬一點、換暖沙色系',
]
const levels = { critical: '優先處理', warning: '建議調整', info: '貼心提醒' }
type Props = Pick<Tools, 'plan' | 'select' | 'commit'> & {
  open: boolean
  close: () => void
  audit: AuditResult
}
type Entry = PlannerTurn & { proposals?: PlannerProposal[] }
export default function PlannerDrawer({ plan, select, commit, audit, open, close }: Props) {
  const [health, tab] = useState(false)
  const [thread, setThread] = useState<Entry[]>([])
  const [input, edit] = useState('')
  const [busy, loading] = useState(false)
  const [error, fail] = useState('')
  const [changes, show] = useState<string[]>([])
  const current = useRef(plan)
  const latest = useRef<HTMLDivElement>(null)
  useEffect(() => {
    current.current = plan
  }, [plan])
  useEffect(() => {
    latest.current?.scrollIntoView?.({ block: 'nearest' })
  }, [thread, open, health])
  async function run(task: () => Promise<void>) {
    if (busy) return
    loading(true)
    fail('')
    show([])
    try {
      await task()
    } catch (e) {
      fail(message(e))
    } finally {
      loading(false)
    }
  }
  function send(text: string, preset = -1) {
    const content = text.trim()
    if (!content || busy) return
    const history = thread.map(({ role, content }) => ({ role, content }))
    setThread([...thread, { role: 'user', content }])
    edit('')
    void run(async () => {
      const res = await api.plannerChat(plan.id, {
        message: content,
        history,
        plan,
        mode: preset < 0 ? 'auto' : preset === 3 ? 'refine' : 'propose',
      })
      setThread((t) => [...t, { role: 'assistant', content: res.reply, proposals: res.proposals }])
    })
  }
  function fix() {
    void run(async () => {
      const result = await api.plannerAutofix(plan.id, plan)
      if (current.current !== plan) {
        fail('平面圖已變更，請重新調整。')
        return
      }
      if (result.changes.length) commit(result.plan)
      show([result.summary, ...result.changes])
    })
  }
  if (!open) return null
  return (
    <div
      className="planner"
      role="dialog"
      aria-label="AI 空間規劃師"
      onKeyDown={(e) => {
        if (e.key === 'Escape') close()
      }}
    >
      <div className="planner-top">
        <b>AI 空間規劃師</b>
        <button aria-label="關閉規劃師" onClick={close}>
          <X size={18} />
        </button>
      </div>
      <div className="planner-tabs">
        {['對話規劃', '動線健檢'].map((name, i) => (
          <button key={name} aria-pressed={health === !!i} onClick={() => tab(!!i)}>
            {name}
          </button>
        ))}
      </div>
      {error && <div role="alert">{error}</div>}
      <div className="planner-scroll">
        {health ? (
          <>
            <div className="planner-score">
              <strong>{audit.score}</strong> / 100 空間專業評分
              <div>
                優先處理 {audit.criticalCount} 建議調整 {audit.warningCount}
                提醒 {audit.infoCount}
              </div>
            </div>
            {audit.issueCount > 0 ? (
              <button className="planner-action" disabled={busy} onClick={fix}>
                一鍵幫我順一下
              </button>
            ) : (
              <p>健檢良好，目前沒有動線提醒。</p>
            )}
            <div role="status">
              {changes.map((c, i) => (
                <p key={i}>{c}</p>
              ))}
            </div>
            {(Object.keys(levels) as (keyof typeof levels)[]).map((level) => {
              const group = audit.issues.filter((i) => i.severity === level)
              return (
                group.length > 0 && (
                  <div key={level}>
                    <h3>{levels[level]}</h3>
                    {group.map((i) => (
                      <button
                        key={i.id}
                        className="planner-issue"
                        onClick={() => {
                          if (i.itemId) select(i.itemId)
                        }}
                      >
                        <b>
                          {i.title}
                          <ChevronRight size={16} />
                        </b>
                        {i.detail}
                        <br />
                        {i.suggestion}
                      </button>
                    ))}
                  </div>
                )
              )
            })}
          </>
        ) : (
          <>
            <p>想怎麼使用這個家？告訴我生活習慣，或從以下需求開始。</p>
            {presets.map((p, i) => (
              <button key={p} className="planner-chip" disabled={busy} onClick={() => send(p, i)}>
                {p}
              </button>
            ))}
            {thread.map((turn, i) => (
              <div key={i} ref={i === thread.length - 1 ? latest : null}>
                <p className={'planner-' + turn.role}>{turn.content}</p>
                {turn.proposals?.map((p) => (
                  <div className="planner-card" key={p.id}>
                    <b>
                      {p.title}
                      <span>{p.auditSummary.score} 分</span>
                    </b>
                    <small>
                      {p.styleTag} · {p.plan.furniture?.length ?? 0} 件家具
                    </small>
                    <p>{p.summary}</p>
                    <button
                      disabled={busy}
                      onClick={() => {
                        commit(p.plan)
                        show([])
                      }}
                    >
                      預覽套用
                    </button>
                  </div>
                ))}
              </div>
            ))}
          </>
        )}
      </div>
      {busy && <div role="status">正在檢查家具位置與動線…</div>}
      {!health && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            send(input)
          }}
        >
          <textarea
            aria-label="規劃需求"
            placeholder="例如：想在主臥加梳妝台"
            maxLength={2000}
            value={input}
            onChange={(e) => edit(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault()
                send(input)
              }
            }}
          />
          <button aria-label="送出" disabled={busy || !input.trim()}>
            <Send size={18} />
          </button>
        </form>
      )}
    </div>
  )
}
