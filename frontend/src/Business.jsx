import { decisions, product, explain, clause, machine, outcome, when } from './display'
import React, {useState,useEffect} from 'react'
import {Aperture, Bell, LogOut, Store, ShieldCheck} from 'lucide-react'
import {request, readStream} from './client'
import './business.css'

export async function api(token,path,body) {
  const result=await request(path.startsWith('/')?path:'/api/portal/'+path,token,body===undefined ? {} : {
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
  })
  return result.json()
}

export function Gate({children}) {
  const [session,setSession]=useState(null)
  const [error,setError]=useState('')
  const [busy,setBusy]=useState(false)
  const [role,setRole]=useState('merchant')
  function logout() {
    sessionStorage.removeItem('portal-session')
    setSession(null)
  }
  useEffect(()=>{
    const token=sessionStorage.getItem('portal-session')
    if(token) request('/api/auth/me',token).then(r=>r.json()).then(user=>setSession({user,token})).catch(logout)
  },[])
  async function login(e) {
    e.preventDefault()
    const input=Object.fromEntries(new FormData(e.currentTarget))
    setBusy(true); setError('')
    try {
      const r=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(input)})
      if(!r.ok) throw Error(r.status===401?'账号或密码错误':'登录服务暂不可用')
      const data=await r.json()
      if(data.user.role!==role) throw Error('请使用对应角色的登录入口')
      sessionStorage.setItem('portal-session',data.token)
      setSession(data)
    } catch(e) {setError(e.message)} finally {setBusy(false)}
  }
  if(session) return children({...session,logout})
  return <div className="login-bg"><div className="login-box">
    <div className="login-brand"><Aperture size={32}/> 棱审 <small>LENS AUDIT</small></div>
    <h1>商品合规工作台</h1>
    <div className="actions">{[['merchant','商家登录',Store],['reviewer','管理员登录',ShieldCheck]].map(([key,name,Icon])=>
      <button key={key} className={'button '+(role===key?'primary':'')} onClick={()=>{setRole(key);setError('')}}><Icon size={16}/>{name}</button>)}</div>
    <form className="portal-form" onSubmit={login}>
      <label>账号<input name="username" autoComplete="username" required/></label>
      <label>密码<input type="password" name="password" autoComplete="current-password" required/></label>
      {error && <p role="alert">{error}</p>}
      <button disabled={busy} className="button primary">{busy?'正在登录…':'进入工作台'}</button>
    </form>
  </div></div>
}

export function useFeed(session) {
  const [stamp,reload]=useState(0)
  const [notes,setNotes]=useState([])
  function refresh(){reload(n=>n+1)}
  useEffect(()=>{
    if(!session)return
    const controller=new AbortController()
    const {signal}=controller
    async function connect(){
      let cursor=0
      while(!signal.aborted){
        try{
          const res=await request('/api/portal/stream',session.token,{signal,headers:{'Last-Event-ID':String(cursor)}})
          await readStream(res.body,e=>{cursor=e.id;refresh()})
        }catch(e){
          if(signal.aborted)return
          if(e.status===401){session.logout();return}
        }
        await new Promise(resolve=>setTimeout(resolve,1500))
      }
    }
    connect()
    return ()=>controller.abort()
  },[session?.token])
  useEffect(()=>{
    if(!session)return
    let current=true
    api(session.token,'notifications').then(x=>{if(current)setNotes(x)}).catch(()=>{})
    return ()=>{current=false}
  },[stamp,session?.token])
  return {notes,stamp,refresh}
}

export function Account({session,feed,onNote}) {
  const [open,setOpen]=useState(false)
  return <div className="account">
    <span>{session.user.name} · {session.user.role==='reviewer'?'管理员':'商家'}</span>
    <button className="button" onClick={()=>setOpen(!open)}><Bell size={15}/>通知 {feed.notes.filter(n=>!n.read_at).length}</button>
    <button className="button" onClick={session.logout}><LogOut size={14}/>退出</button>
    {open&&<div className="inbox">
      {!feed.notes.length&&<p>暂无通知</p>}
      {feed.notes.map(n=><button key={n.id} onClick={async()=>{
        await api(session.token,'notifications/'+n.id+'/read',{})
        feed.refresh();setOpen(false);onNote(n)
      }}>{!n.read_at&&'● '}<strong>{[n.shop_name,n.declaration&&product(n)].filter(Boolean).join(' · ')}</strong>
        <div>{n.merchant_id&&n.content.startsWith(n.merchant_id+' · ')?n.content.slice(n.merchant_id.length+3):n.content}</div><small>{when(n.created_at)}</small></button>)}
    </div>}
  </div>
}

const labels={...decisions,open:'待回复',answered:'已回复',closed:'已解决'}
export function useList(token,path,stamp) {
  const [rows,setRows]=useState([])
  const [error,setError]=useState('')
  useEffect(()=>{
    if(!path)return
    let alive=true
    api(token,path).then(data=>{if(alive){setRows(data);setError('')}}).catch(e=>{if(alive)setError(e.message)})
    return ()=>{alive=false}
  },[token,path,stamp])
  return {rows,error}
}

function reviewHeading(r) {
  if (r.origin==='appeal') return '申诉前初审'
  if (r.decision) return '机器初审'
  if (r.state==='error') return '异常原因'
  if (r.result?.label==='reject') return '驳回原因'
  return r.origin?'待核实内容':'初审说明'
}

export function Records({session,feed,queue='all',onOpen,onResubmit,merchant='',caseId='',runIds=null}) {
  const params=new URLSearchParams({queue})
  if(merchant)params.set('merchant',merchant)
  if(caseId)params.set('case_id',caseId)
  const {rows,error}=useList(session.token,'records?'+params,feed.stamp)
  const [issue,setIssue]=useState('')
  const [pending,setPending]=useState(false)
  const admin=session.user.role==='reviewer'
  const shown=rows.filter(r=>(!runIds||runIds.includes(r.run_id))&&(!caseId||r.case_id===caseId)&&(!merchant||r.merchant_id===merchant))
  async function send(e,id,kind){
    e.preventDefault()
    const data=Object.fromEntries(new FormData(e.currentTarget))
    setIssue('');setPending(true)
    try{await api(session.token,kind+'/'+id,data);feed.refresh()}
    catch(e){setIssue(e.status===409?'该任务已处理，请刷新记录。':e.message)}
    finally{setPending(false)}
  }
  return <section className="portal-panel business">
    <h2>{caseId?'申诉与人工决定':queue==='pending'?'待处理复核':queue==='errors'?'异常任务':'审核记录'} · {shown.length}</h2>
    {(error||issue)&&<p role="alert">{error||issue}</p>}
    {!shown.length&&!caseId&&<p>暂无相关记录</p>}
    {shown.map(r=>{
      const id=r.run_id
      const needs=r.origin&&!r.decision
      const appeal=!admin&&!r.origin&&r.result?.label==='reject'
      return <article key={id}>
        <div className="business-title"><strong>{r.shop_name||'未关联店铺'} · {product(r)}</strong>
          <span data-verdict={r.decision||r.result?.label}>{outcome(r)}</span></div>
        <small>{[r.declaration?.market && r.declaration.market+' 市场',r.declaration?.power_mode,r.declaration?.package_longest_edge_mm && '包装最长边 '+r.declaration.package_longest_edge_mm+' mm',
          r.parent_run_id && '补件或重新申报',when(r.created_at)||r.review_date].filter(Boolean).join(' · ')}</small>
        <div className="rule-detail">B001 v{r.version}　{r.result?.clause_ids?.map(clause).join('、')}</div>
        <p className="review-reason"><b>{reviewHeading(r)}</b>{r.origin==='appeal'||r.decision?machine(r)+' · ':''}{explain(r.result?.reason)||machine(r)}</p>
        {r.appeal&&<p>商家申诉 · {r.appeal}</p>}
        {r.decision&&<p className="portal-note">复核结果 · {labels[r.decision]}　{r.reason}　{r.reviewer_name||'平台审核员'} · {when(r.decided_at)}</p>}
        {!caseId&&<div className="actions">
          <button className="button" onClick={()=>onOpen(r.case_id,r.version,'overview',id)}>查看案件</button>
          {admin&&<button className="button" onClick={()=>onOpen(r.case_id,r.version,'events',id)}>查看执行记录</button>}
        </div>}
        {(appeal||(admin&&needs))&&<form className="portal-form" onSubmit={e=>send(e,id,admin?'reviews':'appeals')}>
          {admin&&<label>复核决定<select name="decision" required defaultValue=""><option disabled value="">请选择</option>
            <option value="pass">通过</option><option value="reject">驳回</option><option value="supplement">要求补件</option></select></label>}
          <label>{admin?'处理理由或补件要求':'申诉理由'}<textarea name="body" maxLength={1000} required/></label>
          <button disabled={pending} className="button primary">{admin?'提交复核决定':'提交申诉'}</button>
        </form>}
        {admin&&queue==='errors'&&<form onSubmit={e=>send(e,id,'retry')}><button className="button primary" disabled={pending}>重新执行</button></form>}
        {!admin&&onResubmit&&(r.decision==='supplement'||r.decision==='reject'||appeal)&&
          <button className="button" onClick={()=>onResubmit(id)}>{r.decision==='supplement'?'补交材料':'修改后重新申报'}</button>}
      </article>
    })}
  </section>
}

export function TicketBoard({session,feed,onOpen,merchant='',focus=''}) {
  const {rows,error}=useList(session.token,'threads',feed.stamp)
  const [filter,setFilter]=useState('')
  const [issue,setIssue]=useState('')
  const [busy,setBusy]=useState(false)
  const shown=rows.filter(t=>(!merchant||t.merchant_id===merchant)&&(!filter||t.status===filter))
  async function post(e,t,action) {
    e.preventDefault()
    const form=e.currentTarget
    setBusy(true)
    try{
      await api(session.token,'tickets/'+t.ticket_id+'/'+action,Object.fromEntries(new FormData(form)))
      form.reset();feed.refresh();setIssue('')
    }catch(e){setIssue(e.message)}finally{setBusy(false)}
  }
  return <section className="portal-panel business">
    <h2>商家咨询 · {shown.length}</h2>
    <label className="portal-filter">处理状态<select value={filter} onChange={e=>setFilter(e.target.value)}>
      <option value="">全部</option><option value="open">待回复</option><option value="answered">已回复</option><option value="closed">已解决</option>
    </select></label>
    {(issue||error)&&<p role="alert">{issue||error}</p>}
    {shown.map(t=><details key={t.id} open={focus===t.ticket_id||undefined}>
      <summary><b>{t.shop_name}　{t.category}</b>　{t.title}　{labels[t.status]}</summary>
      <small>提交于 {when(t.created_at)}</small>
      {t.case_id&&<button className="text-button" onClick={()=>onOpen(t.case_id)}>查看申报 · {product(t)}</button>}
      <Transcript messages={t.messages}/>
      <details><summary>处理事件</summary>
        {t.events.map(event=><small key={event.id}>{when(event.time)} · {event.actor} · {{ticket_open:'创建工单',message:'发送消息',ticket_close:'标记已解决'}[event.action]}</small>)}
      </details>
      {t.status!=='closed'&&<div>
        <form className="portal-form" onSubmit={e=>post(e,t,'reply')}>
          <label>回复<textarea name="body" required maxLength={1000}/></label>
          <button disabled={busy} className="button primary">发送回复</button>
        </form>
        <form onSubmit={e=>post(e,t,'close')}><button disabled={busy} className="button">标记已解决</button></form>
      </div>}
    </details>)}
  </section>
}

export function Transcript({messages}){
  return messages.map(m=><div className="portal-ticket" key={m.id}>
    <small>{m.sender==='merchant'?'商家':'人工客服'} · {when(m.created)}</small><p>{m.body}</p>
  </div>)
}

export function Directory(props){
  const {rows,error}=useList(props.session.token,'merchants',props.feed.stamp)
  const [id,select]=useState('')
  return <><section className="portal-panel business"><h2>商家管理</h2>{error&&<p>{error}</p>}
    {rows.map(m=><article key={m.id}>
      <b>{m.shop_name}</b>　市场 {m.market}
      <p>申报 {m.submissions}　机器驳回 {m.rejects}　工单 {m.tickets}</p>
      <button className="button" onClick={()=>select(id===m.id?'':m.id)}>{id===m.id?'收起':'查看记录'}</button>
    </article>)}
  </section>{id&&<div key={id}><Records {...props} merchant={id}/><TicketBoard {...props} merchant={id}/></div>}</>
}
