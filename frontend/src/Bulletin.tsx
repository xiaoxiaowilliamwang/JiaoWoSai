import {useEffect, useState, type ReactNode} from 'react'
import {Link, NavLink, useLocation} from 'react-router-dom'
import {
  AlertCircle, ArrowUpRight, ArrowDownWideNarrow, Bookmark, CalendarDays, ChevronDown,
  Clock3, Compass, Inbox, LogOut, Moon, RefreshCw, Search, Sun, UserRound, X
} from 'lucide-react'
import './Bulletin.css'

type Article = {name: string, url: string, posted: string|null}
type Competition = {
  id: number, title: string, category: string, articles: Article[], status: string,
  start: string|null, deadline: string|null, verified_at: string
}
type BulletinData = {items: Competition[], synced_at: string|null}
type Props = {
  api: (path:string, method?:string) => Promise<any>,
  user: {id:number, role:string, profile:Record<string,any>}|null,
  toast:(s:string)=>void, logout:()=>void, logo:ReactNode
}

const savedKey = 'jws-guest-bookmarks'
function localBookmarks():number[] {
  try {
    const saved = JSON.parse(localStorage.getItem(savedKey) || '[]')
    return Array.isArray(saved) ? saved.filter(Number.isInteger) : []
  } catch { return [] }
}
function cover(c:Competition) {
  const title = c.title
  if (/创业|创意|创客|创新创业/.test(title)) return 'idea'
  if (/造岛|造百岛|海岛|生态|环保|环境/.test(title)) return 'island'
  if (/机器人|工业|机械|Robo|VEX/i.test(title)) return 'arm'
  if (/人工智能|AI|机器学习|大模型/i.test(title)) return 'bot'
  if (/程序|软件|计算机|编程|数学|ICPC|黑客松|hackathon/i.test(title+c.category)) return 'code'
  return 'rocket'
}

const dateTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone:'Asia/Shanghai', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false
})
const outward = {target:'_blank', rel:'noopener noreferrer'}
function sourceDate(c:Competition, a:Article) {
  return a.posted || c.verified_at?.slice(0,10) || ''
}
function WeChatMark() {
  return <svg className="wx-mark" width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M10.1 16.8c-1.1.1-2.3 0-3.3-.3l-3.4 1.8.9-3C2.3 14 1 12 1 9.6 1 5.7 4.9 2.5 9.7 2.5c4.4 0 8.1 2.7 8.6 6.2-5.6-1-10.3 3.3-8.2 8.1Z"/>
    <path d="M17 9.6c3.7 0 6.6 2.5 6.6 5.5 0 1.7-.9 3.2-2.4 4.2l.8 2.3-2.7-1.3c-.7.2-1.5.3-2.3.3-3.6 0-6.6-2.5-6.6-5.5s3-5.5 6.6-5.5Z"/>
    <g fill="var(--panel)">{[[6.7,7.7],[12.7,7.7],[14.5,13.6],[19.2,13.6]].map(([x,y])=><circle key={x} cx={x} cy={y} r={y>10?0.9:1.16}/>)}</g>
  </svg>
}
function Picker({label, value, options, set, icon}:{
  label:string, value:string, options:string[], set:(x:string)=>void, icon?:ReactNode
}) {
  return <label className="wx-picker">
    {icon}<span>{value}</span><ChevronDown size={15}/>
    <select aria-label={label} value={value} onChange={e=>set(e.target.value)}>
      {options.map(t=><option key={t}>{t}</option>)}
    </select>
  </label>
}

function EventRow({item:c, article:a, saved, pending, toggle}:{
  item:Competition, article:Article, saved:boolean, pending:boolean, toggle:()=>void
}) {
  // Keep the original heading available to screen readers and in the tooltip.
  const heading=c.title.replace(/^(报名开启|赛事报名|报名通知)\s*[｜|：:]\s*/, '')
    .replace(/[，,]奖金丰厚[！!]?$/, '').trim()||c.title
  const closed=c.status==='已截止'
  const date=sourceDate(c,a)
  const label=c.status==='报名中'?'去原文报名':'查看原文'
  return <article className={'wx-event'+(closed?' is-closed':'')}>
    <a className="wx-event-link" href={a.url} {...outward} aria-label={c.title+'，'+label+'（新窗口）'}>
      <span aria-hidden="true" className={'wx-picture wx-'+cover(c)} />
      <div className="wx-body">
        <h2 title={c.title}>{heading}</h2>
        <div className="wx-meta">
          <span className="wx-source"><WeChatMark/>{a.name}</span>
          {date&&<time dateTime={date}>{date.replaceAll('-','.')} {a.posted?'发布':'核验'}</time>}
        </div>
      </div>
      <div className="wx-dates">
        <span className="wx-status" data-state={c.status}><i/>{c.status==='待确认'?'报名时间待确认':c.status}</span>
        {c.deadline&&<span><CalendarDays size={14}/>{c.deadline.replaceAll('-','.')} 截止</span>}
      </div>
      <span className="wx-open">{label}<ArrowUpRight size={17}/></span>
    </a>
    <button className="wx-icon wx-bookmark" disabled={pending} onClick={toggle} aria-pressed={saved}
      aria-label={(saved?'取消收藏':'收藏')+c.title} title={saved?'取消收藏':'收藏赛事'}>
      <Bookmark size={20} fill={saved?'currentColor':'none'}/>
    </button>
  </article>
}

export function Bulletin({api, user, toast, logout, logo}:Props) {
  const savedOnly=useLocation().pathname==='/saved'
  const [dark,setDark]=useState(localStorage.getItem('jws-theme')==='dark')
  const [data,setData]=useState<BulletinData|null>(null)
  const [error,setError]=useState(false)
  const [attempt,setAttempt]=useState(0)
  const [saved,setSaved]=useState<number[]>(user?[]:localBookmarks)
  const [pending,setPending]=useState<number[]>([])
  const [query,setQuery]=useState('')
  const [status,setStatus]=useState('全部赛事')
  const [source,setSource]=useState('全部公众号')
  const [sort,setSort]=useState('最新发布')
  const [limit,setLimit]=useState(12)
  const [showProfile,setShowProfile]=useState(false)

  useEffect(()=>{
    document.documentElement.classList.toggle('dark',dark)
    localStorage.setItem('jws-theme',dark?'dark':'light')
  },[dark])
  useEffect(()=>{
    let alive=true
    async function load() {
      try {
        const next=await api('/wechat/competitions')
        if(alive){setData(next);setError(false)}
      } catch {if(alive) setError(true)}
    }
    load()
    const onFocus=()=>{if(!document.hidden) load()}
    const timer=window.setInterval(onFocus, 5*60*1000)
    document.addEventListener('visibilitychange',onFocus)
    return ()=>{alive=false;window.clearInterval(timer);document.removeEventListener('visibilitychange',onFocus)}
  },[attempt,api])
  useEffect(()=>{
    let alive=true
    if(!user){setSaved(localBookmarks());return}
    setSaved([])
    api('/me/saved-competitions').then(ids=>{if(alive)setSaved(ids)})
      .catch(()=>{if(alive)toast('暂时无法读取账户收藏，请刷新重试')})
    return ()=>{alive=false}
  },[user?.id,api,toast])
  useEffect(()=>{reset();setShowProfile(false)},[savedOnly])
  useEffect(()=>{setLimit(12)},[query,source,status,sort])
  function reset(){setQuery('');setStatus('全部赛事');setSource('全部公众号');setSort('最新发布')}
  async function bookmark(id:number) {
    setPending(p=>[...p,id])
    try {
      const add=user?(await api('/favorites/competition/'+id,'POST')).favorite:!saved.includes(id)
      const updated=(list:number[])=>add?[...list.filter(x=>x!==id),id]:list.filter(x=>x!==id)
      if(!user) localStorage.setItem(savedKey, JSON.stringify(updated(saved)))
      setSaved(updated)
      toast(add?(user?'已加入我的收藏':'已收藏到此浏览器'):'已取消收藏')
    } catch {toast('收藏未保存，请重试')}
    finally {setPending(p=>p.filter(n=>n!==id))}
  }

  const items=(data?.items||[]).filter(c=>!savedOnly||saved.includes(c.id))
  const accounts=[...new Set(items.flatMap(c=>c.articles.map(a=>a.name)))]
  const selected=accounts.includes(source)?source:'全部公众号'
  const keyword=query.trim().toLowerCase()
  const matches=items.flatMap(c=>{
    const a=c.articles.find(a=>(selected==='全部公众号'||selected===a.name) &&
      [c.title,c.category,a.name].join(' ').toLowerCase().includes(keyword))
    return a?[{c,a}]:[]
  })
  const statuses=['全部赛事','报名中',...((status==='未开始'||items.some(c=>c.status==='未开始'))?['未开始']:[]),'待确认','已截止']
  const results=matches.filter(({c})=>status==='全部赛事'||status===c.status).sort((x,y)=>{
    if(sort==='截止时间') {
      const rank=(c:Competition)=>c.status==='已截止'?2:c.deadline?0:1
      const diff=rank(x.c)-rank(y.c)||(x.c.deadline||'').localeCompare(y.c.deadline||'')
      if(diff) return diff
    }
    return sourceDate(y.c,y.a).localeCompare(sourceDate(x.c,x.a))||y.c.id-x.c.id
  })
  const admin=!user||user.role==='admin'
  const synced=data?.synced_at
  return <div className="wx-page" onKeyDown={e=>{if(e.key==='Escape')setShowProfile(false)}}>
    <header className="wx-header">
      <div className="wx-wrap wx-navigation">
        <Link to="/" className="wx-brand" onClick={reset}>{logo}</Link>
        <nav aria-label="主导航">
          <NavLink to="/" end onClick={reset}><Compass size={18}/>赛事广场</NavLink>
          <NavLink to="/saved"><Bookmark size={18}/>我的收藏</NavLink>
          {admin?<Link to="/admin?tab=sources"><WeChatMark/>公众号管理</Link>
            :<Link to="/competitions"><CalendarDays size={18}/>赛事大厅</Link>}
        </nav>
        <div className="wx-actions">
          <button className="wx-icon" onClick={()=>setDark(!dark)} title={dark?'浅色模式':'深色模式'}
            aria-label={dark?'浅色模式':'深色模式'}>{dark?<Sun size={20}/>:<Moon size={20}/>}</button>
          <div className="wx-separator"/>
          {user?<div className="wx-user" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))setShowProfile(false)}}>
            <button className="wx-me" aria-expanded={showProfile} onClick={()=>setShowProfile(!showProfile)}>
              <span>{user.profile.name.slice(0,1)}</span><b>{user.profile.name}</b><ChevronDown size={14}/>
            </button>
            {showProfile&&<div className="wx-menu">
              <Link to="/assistant">进入工作台</Link>
              {admin&&<Link to="/admin">审核队列</Link>}
              <Link to="/profile">个人中心</Link>
              <button onClick={()=>{setShowProfile(false);logout()}}><LogOut size={15}/>退出登录</button>
            </div>}
          </div>:<Link className="wx-login" to="/login"><UserRound size={17}/>登录</Link>}
        </div>
      </div>
    </header>
    <main className="wx-wrap">
      <section className="wx-hero">
        <div className="wx-copy">
          <h1>{savedOnly?'我的收藏':<>校园赛事<span>速递</span></>}</h1>
          <p>{savedOnly?(user?'已收藏的公众号赛事':'收藏保存在此浏览器，登录后可查看账户收藏。'):
            '汇总公众号赛事，直达报名原文'}</p>
          <form role="search" className="wx-search" onSubmit={e=>{e.preventDefault();setQuery(query.trim());e.currentTarget.querySelector('input')?.blur()}}>
            <Search size={20}/>
            <input aria-label="搜索赛事或公众号" placeholder="搜索赛事名称、关键词或公众号" value={query}
              onChange={e=>setQuery(e.target.value)} maxLength={160}/>
            {query&&<button type="button" onClick={()=>setQuery('')} className="wx-icon" aria-label="清空搜索"><X size={17}/></button>}
            <button type="submit">搜索</button>
          </form>
        </div>
        <img src="/cup.webp" alt="" width="960" height="446" fetchPriority="high"/>
      </section>
      <section aria-label="赛事列表">
        <div className="wx-controls">
          <div className="wx-tabs" role="group" aria-label="报名状态">
            {statuses.map(s=><button key={s} aria-pressed={status===s} onClick={()=>setStatus(s)}>
              {s}{s==='全部赛事'&&data&&<span>{matches.length}</span>}
            </button>)}
          </div>
          <div className="wx-options">
            <Picker label="筛选公众号" value={selected} options={['全部公众号',...accounts]} set={setSource}/>
            <Picker label="排序" value={sort} options={['最新发布','截止时间']} set={setSort} icon={<ArrowDownWideNarrow size={16}/>}/>
          </div>
        </div>
        {error&&<div className="wx-empty" role="alert"><AlertCircle/>暂时无法刷新赛事
          <button onClick={()=>{setError(false);setAttempt(n=>n+1)}}>重新加载</button></div>}
        {!data&&!error&&<div className="wx-empty" role="status">正在读取赛事…</div>}
        {data&&!results.length&&!error&&<div className="wx-empty">
          <Inbox size={36}/>
          {!items.length?(savedOnly?<>还没有收藏赛事<Link to="/">去赛事广场</Link></>:
            <>还没有已发布的公众号赛事{admin&&<Link to="/admin?tab=sources">管理公众号</Link>}</>):
            <>没有符合条件的赛事<button onClick={reset}>清除筛选</button></>}
        </div>}
        <div className="wx-list" aria-live="polite">
          {results.slice(0,limit).map(({c,a})=><EventRow key={c.id} item={c} article={a}
            saved={saved.includes(c.id)} pending={pending.includes(c.id)} toggle={()=>bookmark(c.id)}/>)}
        </div>
        {results.length>limit&&<button className="wx-more" onClick={()=>setLimit(limit+12)}>加载更多<ChevronDown size={16}/></button>}
        <footer className="wx-footer">
          {synced&&<span><RefreshCw size={13}/>最近同步 {dateTime.format(new Date(synced))}</span>}
          <span><Clock3 size={14}/>报名时间及方式以公众号原文为准</span>
        </footer>
      </section>
    </main>
  </div>
}
