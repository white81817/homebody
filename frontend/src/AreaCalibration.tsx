import { useTitleArea } from './ImportArea'
import { useState } from 'react'
import { calibrateArea, interiorArea, PING_M2 } from './lib/plan/edit'
import { scaleConfirmed } from './lib/plan/issues'
import type { PlanV1 } from './lib/plan/types.gen'

export function AreaCalibration({
  plan,
  apply,
  line,
}: {
  plan: PlanV1
  apply: (p: PlanV1) => void
  line: () => void
}) {
  const [ping, setPing] = useState('')
  const title = useTitleArea()
  const total = interiorArea(plan)
  const suggestion = plan.extraction?.scaleSuggestion
  const target = ping ? Number(ping) * PING_M2 : (suggestion?.areaM2 ?? 0)
  const ids = ping ? undefined : suggestion?.roomIds
  const measured = interiorArea(plan, ids)
  const factor = Math.sqrt(target / measured)
  const implied = total * factor * factor
  const valid = Number.isFinite(factor) && factor > 0 && target <= 100000 && measured > 0
  const confirmed = scaleConfirmed(plan)
  return (
    <section className="calibration">
      <h3>{confirmed ? '比例已確認' : '輸出與 3D 前請先確認比例'}</h3>
      {total > 0 && (
        <p>
          目前室內淨面積 {total.toFixed(2)} m²（{(total / PING_M2).toFixed(2)} 坪），不含陽台。
        </p>
      )}
      <details open={!confirmed}>
        <summary>以面積或已知長度校正</summary>
        {total > 0 && (
          <>
            {suggestion && (
              <p>
                圖面建議依據 · {suggestion.label}（{suggestion.areaM2.toFixed(2)} m²）
              </p>
            )}
            <p>權狀坪數可能含公設，請優先採用室內、主建物或各房間面積。</p>
            <label>
              室內坪數
              <input
                type="number"
                min="0.01"
                step="any"
                placeholder="自行輸入"
                value={ping}
                onChange={(e) => setPing(e.target.value)}
              />
            </label>
            {valid && (
              <p>
                預估室內 {implied.toFixed(2)} m²（
                {(implied / PING_M2).toFixed(2)} 坪）
                {plan.source && <> · {(plan.source.transform.mmPerPx * factor).toFixed(2)} mm/px</>}
              </p>
            )}
            {(suggestion || ping) && (
              <button
                className="primary"
                disabled={!valid}
                onClick={() => {
                  apply(calibrateArea(plan, target, ids))
                  setPing('')
                }}
              >
                {ping ? '確認輸入坪數' : '採用建議比例'}
              </button>
            )}
            <details className="title-area">
              <summary>權狀坪數＋公設比</summary>
              <p>換算結果將套用至室內淨面積，不含陽台。</p>
              {title.fields}
              <small>{title.error || '換算室內約 ' + title.ping.toFixed(1) + ' 坪'}</small>
              <button
                disabled={!!title.error}
                onClick={() => apply(calibrateArea(plan, title.ping * PING_M2))}
              >
                依權狀＋公設比校正
              </button>
            </details>
          </>
        )}
        <button onClick={line}>以已知長度校正</button>
      </details>
    </section>
  )
}
