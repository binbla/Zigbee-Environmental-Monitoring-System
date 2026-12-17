import { useEffect, useState, type FormEvent } from 'react'
import { Check, Globe, Radio, RotateCcw, Save, Timer } from 'lucide-react'
import { api, ApiError } from '../api/client'
import { Empty, Heading } from '../components/Common'
import './settings.css'

interface Options {
  web_title: string
  prefer_availability: boolean
  device_offline_seconds: number
  metric_stale_seconds: number
  ws_idle_refresh_seconds: number
}
interface RecordData { values: Options; defaults: Options; revision: string }

const intervals = [
  ['device_offline_seconds', '节点离线超时', '按通信时间判断时，超过此时长未收到有效数据的节点显示为离线。'],
  ['metric_stale_seconds', '读数有效期', '超过此时长的读数不再参与总览均值和机房热力图。'],
  ['ws_idle_refresh_seconds', '空闲刷新间隔', '没有新消息时重新计算节点状态并推送快照。反向代理的超时应更长。'],
] as const

export default function Settings({refresh}: {refresh: () => void}) {
  const [record, setRecord] = useState<RecordData>()
  const [draft, setDraft] = useState<Options>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(false)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api<RecordData>('/settings', {signal: controller.signal}).then(data => {
      setRecord(data); setDraft(data.values); setError(''); setSaved(false)
    }).catch(reason => { if (!controller.signal.aborted) setError(reason.message) })
    return () => controller.abort()
  }, [reload])

  const retry = <button type="button" className="secondary" onClick={() => setReload(n => n + 1)}>重新加载</button>
  if (!record || !draft) return <Empty message={error || '正在读取设置'} action={error && retry}/>
  const changed = (Object.keys(draft) as (keyof Options)[]).some(key => draft[key] !== record.values[key])
  function edit(values: Partial<Options>) {
    setSaved(false)
    setDraft(current => current && {...current, ...values})
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!draft || !record || saving) return
    setSaving(true); setSaved(false); setError('')
    try {
      const result = await api<RecordData>('/settings', {
        method: 'PUT', body: JSON.stringify({revision: record.revision, values: draft}),
      })
      setRecord(result); setDraft(result.values); setSaved(true)
      document.title = result.values.web_title
      refresh()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '保存失败，请检查连接')
    } finally { setSaving(false) }
  }

  return <>
    <Heading label="管理控制台" title="系统设置" caption="保存后立即应用到所有在线控制台。"/>
    <form className="settings" onSubmit={submit}>
      <fieldset disabled={saving}>
        <section className="panel">
          <h2><Globe size={18}/>网站标识</h2>
          <div className="site-config">
            <label>网站标题<input required maxLength={64} value={draft.web_title}
              onChange={e => edit({web_title: e.target.value})}/>
              <small>浏览器标签页和登录页公开显示，最多 64 个字符。</small>
            </label>
            <div className="tab-preview" aria-hidden="true">
              <span><Radio size={14}/><b>{draft.web_title.trim() || '网站标题'}</b>×</span>
            </div>
          </div>
        </section>
        <section className="panel">
          <h2><Timer size={18}/>节点与实时数据</h2>
          <label className="setting-row">
            <span>优先使用 Zigbee2MQTT 在线状态<small>当 availability 不早于最近通信时优先采用。关闭后按通信时间判断。网关离线时节点状态始终为未知。</small></span>
            <input type="checkbox" role="switch" checked={draft.prefer_availability}
              onChange={e => edit({prefer_availability: e.target.checked})}/>
          </label>
          {intervals.map(([key, title, hint]) => <label className="setting-row" key={key}>
            <span>{title}<small>{hint}</small></span>
            <span className="setting-duration"><input aria-label={title} type="number" required min={1} step={1}
              max={key === 'ws_idle_refresh_seconds' ? 86400 : Number.MAX_SAFE_INTEGER}
              value={Number.isNaN(draft[key]) ? '' : draft[key]}
              onChange={e => edit({[key]: e.target.valueAsNumber})}/>秒</span>
          </label>)}
        </section>
        <div className="settings-actions">
          <button type="button" className="secondary" onClick={() => edit(record.defaults)}><RotateCcw size={14}/>恢复默认值</button>
          <span role="status">{saved ? <><Check size={15}/>已保存并生效</> : changed ? '有未保存的修改' : ''}</span>
          <button className="primary" disabled={!changed || !draft.web_title.trim()}><Save size={15}/>{saving ? '正在保存' : '保存设置'}</button>
        </div>
        {error && <div role="alert" className="form-error">{error} {retry}</div>}
      </fieldset>
    </form>
  </>
}
