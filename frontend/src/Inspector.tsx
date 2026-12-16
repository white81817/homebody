import {Trash2, RotateCw, RotateCcw} from 'lucide-react'
import {wallLength} from './lib/plan/derive'
import {OPENING_LABELS,deleteWall,deleteOpening,updateWall,updateRoom,updateOpening} from './lib/plan/edit'
import {ROOM_NAME_PRESETS} from './lib/plan/roomTypes'
import {angle,replaceItem} from './lib/furniture/snap'
import type {Tools} from './Workspace'

function Field({label,value,min=0,max=20000,change}:{label:string,value:number,min?:number,max?:number,change:(v:number)=>void}){
 return <label>{label}<input key={value} type="number" min={min} max={max} defaultValue={value} required onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur()}} onBlur={e=>{
 if(e.target.checkValidity())change(e.target.valueAsNumber)
 else e.target.value=String(value)
 }}/></label>
}
export function FurnitureTools({plan,commit,selection,select}:Tools){
 const f=plan.furniture?.find(x=>x.id===selection)
 if(!f)return null
 return <div className="itemtools"><b>{f.label}</b>
 <div className="row">{[-1,1].map(i=><button key={i} title={i===1?'順時針旋轉':'逆時針旋轉'} onClick={()=>commit(replaceItem(plan,{...f,rotation:angle(f.rotation+i*15)}))}>{i===1?<RotateCw/>:<RotateCcw/>}15°</button>)}{Math.round(f.rotation)}°
 <button title="移除家具" onClick={()=>{commit({...plan,furniture:plan.furniture?.filter(x=>x.id!==selection)});select('')}}><Trash2/></button></div>
 </div>
}
export default function Inspector(tools:Tools){
 const {plan,selection:id,select,commit}=tools
 const wall=plan.walls?.find(x=>x.id===id)
 const o=plan.openings?.find(x=>x.id===id)
 const r=plan.rooms?.find(x=>x.id===id)
 const f=plan.furniture?.find(x=>x.id===id)
 const remove=<button onClick={()=>{commit(wall?deleteWall(plan,id):deleteOpening(plan,id));select('')}}><Trash2/>{wall?'刪除牆與門窗':'刪除門窗'}</button>
 if(wall)return <section><h3>牆面　{Math.round(wallLength(wall))} mm</h3>
 <Field label="牆厚" min={50} max={600} value={wall.thickness} change={thickness=>commit(updateWall(plan,id,{thickness}))}/>
 <Field label="牆高" min={500} value={wall.height??plan.defaults?.wallHeight??3000} change={height=>commit(updateWall(plan,id,{height}))}/>
 {remove}</section>
 if(o)return <section><h3>{OPENING_LABELS[o.type]}</h3>
 {(['offset','width','sill','height'] as const).map((k,i)=><Field key={k} label={['距牆起點','寬度','底部離地','高度'][i]} min={i%2} max={i?20000:1000000} value={o[k]} change={v=>commit(updateOpening(plan,id,{[k]:v}))}/>)}{remove}</section>
 if(r)return <section><h3>空間設定</h3><label>名稱<input list="names" key={r.name} defaultValue={r.name} maxLength={40} onKeyDown={e=>{if(e.key==='Enter'&&!e.nativeEvent.isComposing)e.currentTarget.blur()}} onBlur={e=>{const name=e.target.value.trim();if(name)commit(updateRoom(plan,id,{name}));else e.target.value=r.name}}/></label>
 <datalist id="names">{ROOM_NAME_PRESETS.map(s=><option key={s}>{s}</option>)}</datalist>
 <Field label="天花板高" min={500} value={r.ceilingHeight??plan.defaults?.ceilingHeight??2800} change={ceilingHeight=>commit(updateRoom(plan,id,{ceilingHeight}))}/></section>
 if(f)return <section><FurnitureTools {...tools}/><p>{f.size.w} × {f.size.d} × {f.size.h} mm</p><p>拖曳圓點旋轉，按住 Shift 可自由旋轉或暫停靠牆吸附。紅框表示家具與牆重疊。</p></section>
 return <section><h3>空間清單</h3>{plan.rooms?.map(r=><button className="room" key={r.id} onClick={()=>select(r.id)}>{r.name}</button>)}</section>
}
