import { useState, type FormEvent } from 'react'
import {
  AlertCircle, CheckCircle2, Clock3, Globe2, LoaderCircle, MessagesSquare,
  Plus, RefreshCw, Rss, Braces
} from 'lucide-react'
import './SourceManager.css'

type SourceManagerProps = {
  overview: Record<string, any>
  act: (path: string, method?: string, data?: any, msg?: string | ((job: Record<string, any>) => string)) => Promise<any>
}

const kinds = {
  wechat: { label: '微信公众号', icon: MessagesSquare },
  website: { label: '公开网站', icon: Globe2 },
  rss: { label: 'RSS', icon: Rss },
  api: { label: '公开 API', icon: Braces },
}
type Kind = keyof typeof kinds
type Source = {
  id: number
  kind: Kind
  name: string
  url: string
  enabled: boolean
  last_job: { status: string, created_at: string, detail: string } | null
}
const statuses: Record<string, string> = {
  success: '同步成功', failed: '同步失败', partial: '部分成功', running: '同步中',
}
const clock = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
})

function LastSync({ job, running }: { job: Source['last_job'], running: boolean }) {
  if (running) return <span className="sm-pending" role="status">正在读取最新内容，请稍候…</span>
  if (!job) return <span>暂无同步记录</span>
  const date = new Date(job.created_at)
  return <div className="sm-job">
    <div>
      <strong className={'sm-' + job.status}>{statuses[job.status] || job.status}</strong>
      <time dateTime={job.created_at} title="北京时间">
        {Number.isNaN(date.valueOf()) ? job.created_at : clock.format(date)}
      </time>
    </div>
    {job.detail && <p>{job.detail}</p>}
  </div>
}

export function SourceManager({ overview, act }: SourceManagerProps) {
  const [kind, setKind] = useState<Kind>('wechat')
  const [name, setName] = useState('')
  const [reference, setReference] = useState('')
  const [enabled, setEnabled] = useState(true)
  const [saving, setSaving] = useState(false)
  const [running, setRunning] = useState<number | null>(null)
  const [changing, setChanging] = useState<number | null>(null)
  const [error, setError] = useState('')
  const wechat = kind === 'wechat'
  const configured = !!overview.wechat_configured
  const sources: Source[] = overview.sources || []
  const accounts = sources.filter(s => s.kind === 'wechat')
  const others = sources.filter(s => s.kind !== 'wechat')

  function selectKind(value: Kind) {
    setKind(value)
    setName('')
    setReference('')
    setEnabled(value === 'wechat')
    setError('')
  }

  async function addSource(event: FormEvent) {
    event.preventDefault()
    const title = name.trim()
    const url = reference.trim() || (wechat ? title : '')
    if (!title || !url) {
      setError(wechat ? '请填写公众号名称。' : '请填写来源名称和链接。')
      return
    }
    if (wechat && /:\/\//.test(title)) {
      setError('请把微信原文链接填入「原始 ID 或文章链接」，并补充公众号名称。')
      return
    }
    setSaving(true)
    setError('')
    try {
      await act('/admin/sources', 'POST', { kind, name: title, url, enabled },
        wechat ? '公众号已添加，可在下方查看同步状态' : '数据源已添加')
      setName('')
      setReference('')
    } catch (e) {
      setError(e instanceof Error ? e.message : '添加失败，请重试。')
    } finally {
      setSaving(false)
    }
  }

  async function changeSource(source: Source, action: 'run' | 'toggle') {
    const setBusy = action === 'run' ? setRunning : setChanging
    setBusy(source.id)
    try {
      await act('/admin/sources/' + source.id + '/' + action, 'POST', undefined, result =>
        action === 'toggle'
          ? (result.enabled ? '已开启定时同步' : '已暂停定时同步')
          : [statuses[result.status], result.detail].filter(Boolean).join(' · '))
    } catch {
      // The shared action handler displays network and API errors.
    } finally {
      setBusy(null)
    }
  }

  function sourceList(rows: Source[], title: string) {
    return <section className="sm-list">
      <h3>{title} <span>{rows.length}</span></h3>
      {rows.length === 0 && <p className="sm-empty">添加公众号后，可在这里查看最近一次同步结果。</p>}
      {rows.map(source => {
        const type = kinds[source.kind] || kinds.website
        const Icon = type.icon
        const busy = running === source.id
        const needsConfig = source.kind === 'wechat' && !configured
        const automatic = source.enabled && !needsConfig
        return <article className="sm-row" key={source.id}>
          <div className="sm-account">
            <span className={'sm-icon ' + (source.kind === 'wechat' ? 'sm-chat' : '')}><Icon size={19}/></span>
            <div>
              <strong>{source.name}</strong>
              <p title={source.url}>{source.kind !== 'wechat' && type.label + ' · '}
                {source.kind === 'wechat' && source.name === source.url && !source.url.startsWith('gh_')
                  ? '同步时按名称匹配' : source.url}
              </p>
            </div>
          </div>
          <div className="sm-history"><LastSync job={source.last_job} running={busy}/></div>
          <div className="sm-controls">
            <button type="button" className="sm-toggle" role="switch" aria-checked={source.enabled}
              aria-label={source.name + ' 定时同步'} disabled={changing !== null || busy}
              onClick={() => changeSource(source, 'toggle')}>
              <span aria-hidden="true"/>
              {changing === source.id ? '设置中' : automatic ? '自动同步' : source.enabled ? '待配置' : '仅手动'}
            </button>
            <button className="btn secondary small" type="button"
              aria-label={source.name + (busy ? ' 同步中' : ' 立即同步')}
              disabled={needsConfig || running !== null || changing === source.id}
              title={needsConfig ? '请先配置次幂数据' : source.kind === 'wechat' ? '手动同步也会按次计费' : '立即读取最新内容'}
              onClick={() => changeSource(source, 'run')}>
              {busy ? <LoaderCircle className="sm-spin" size={15}/> : <RefreshCw size={14}/>}
              {busy ? '同步中…' : '立即同步'}
            </button>
          </div>
        </article>
      })}
    </section>
  }

  if (!overview.sources) return <p className="muted" role="status">正在加载数据源…</p>
  return <div className="source-manager">
    <div className="sm-header">
      <h2>添加来源</h2>
      <span className={configured ? 'sm-success' : 'sm-partial'}>
        {configured ? <CheckCircle2 size={15}/> : <AlertCircle size={15}/>}
        次幂数据{configured ? '已配置' : '待配置'}
      </span>
    </div>
    {!configured && <p className="sm-notice">
      可以先保存公众号。请在后端设置 CIMIDATA_APP_ID 和 CIMIDATA_APP_SECRET，重启服务后才能同步。
    </p>}
    <form className="sm-form" onSubmit={addSource}>
      <div className="sm-fields">
        <label>来源类型
          <select value={kind} disabled={saving} onChange={e => selectKind(e.target.value as Kind)}>
            {Object.entries(kinds).map(([value, type]) => <option key={value} value={value}>{type.label}</option>)}
          </select>
        </label>
        <label>{wechat ? '公众号名称' : '来源名称'}
          <input required disabled={saving} maxLength={150} value={name} onChange={e => setName(e.target.value)}
            placeholder={wechat ? '填写完整名称即可添加' : '例如学院通知'}/>
        </label>
        <label>{wechat ? '原始 ID 或文章链接（选填）' : '来源链接'}
          <input required={!wechat} disabled={saving} maxLength={3000} type={wechat ? 'text' : 'url'}
            value={reference} onChange={e => setReference(e.target.value)}
            placeholder={wechat ? 'gh_… 或微信文章原文链接' : 'https://…'}/>
        </label>
        <button type="submit" className="btn primary" disabled={saving}>
          {saving ? <LoaderCircle className="sm-spin" size={16}/> : <Plus size={16}/>}
          {saving ? '保存中…' : wechat ? '添加公众号' : '添加数据源'}
        </button>
      </div>
      <label className="checkbox">
        <input type="checkbox" checked={enabled} disabled={saving} onChange={e => setEnabled(e.target.checked)}/>
        开启定时同步{wechat ? '（每 24 小时）' : '（每 6 小时）'}
      </label>
      {error && <p className="sm-failed" role="alert">{error}</p>}
    </form>
    <p className="sm-hint"><Clock3 size={15}/><span>后端运行时，定时任务会检查最新发文。公众号列表和正文按次计费，手动同步也会产生费用。识别出的赛事需在「审核队列」确认后发布。</span></p>
    {sourceList(accounts, '微信公众号')}
    {others.length > 0 && sourceList(others, '其他来源')}
  </div>
}
