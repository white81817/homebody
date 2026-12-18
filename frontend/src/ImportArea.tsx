import { useState } from 'react'
import { PING_M2 } from './lib/plan/edit'
import type { ExtractRequest } from './lib/plan/types.gen'

export function useTitleArea() {
  const [title, setTitle] = useState('')
  const [ratio, setRatio] = useState('')
  const titlePing = Number(title),
    publicRatioPct = Number(ratio)
  const error =
    !title || !ratio
      ? '請輸入權狀坪數與公設比'
      : titlePing <= 0
        ? '坪數需大於 0'
        : titlePing > 800
          ? '權狀坪數需在 800 坪以內'
          : publicRatioPct < 0 || publicRatioPct >= 80
            ? '公設比需介於 0–79%'
            : ''
  const ping = titlePing * (1 - publicRatioPct / 100)
  const fields = (
    <div className="area-fields">
      <label>
        權狀坪數（坪）
        <input
          type="number"
          step="any"
          placeholder="34"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label>
        公設比（%）
        <input
          type="number"
          step="any"
          placeholder="33"
          value={ratio}
          onChange={(e) => setRatio(e.target.value)}
        />
      </label>
    </div>
  )
  return { fields, error, ping, body: { titlePing, publicRatioPct } }
}

const modes = ['自動推估', '室內坪數', '權狀＋公設比'] as const

export function useImportArea(disabled: boolean) {
  const [mode, setMode] = useState<(typeof modes)[number]>('自動推估')
  const [value, setValue] = useState('')
  const title = useTitleArea()
  const indoorPing = Number(value)
  let error = ''
  let body: ExtractRequest = {}
  let preview = ''
  if (mode === '室內坪數') {
    error = !value
      ? '請輸入室內坪數'
      : indoorPing <= 0
        ? '坪數需大於 0'
        : indoorPing > 500
          ? '室內坪數需在 500 坪以內'
          : ''
    body = { indoorPing }
    preview = '約 ' + (indoorPing * PING_M2).toFixed(1) + ' m²'
  } else if (mode === '權狀＋公設比') {
    error = title.error
    body = title.body
    preview = '換算室內約 ' + title.ping.toFixed(1) + ' 坪（' + (title.ping * PING_M2).toFixed(1) + ' m²）'
  }
  const section = (
    <fieldset className="import-area" disabled={disabled}>
      <legend>比例尺換算（選填）</legend>
      <div className="area-options">
        {modes.map((m) => (
          <label key={m}>
            <input type="radio" name="area-mode" checked={mode === m} onChange={() => setMode(m)} />
            {m}
          </label>
        ))}
      </div>
      {mode === '室內坪數' && (
        <label>
          室內坪數（坪）
          <input
            type="number"
            step="any"
            placeholder="22.5"
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
        </label>
      )}
      {mode === '權狀＋公設比' && title.fields}
      {error ? <span role="alert">{error}</span> : preview && <output>{preview}</output>}
      <small>系統會依辨識出的室內封閉空間（含陽台）換算比例尺，之後仍可在平面校正微調。</small>
    </fieldset>
  )
  return { body, error, section }
}
