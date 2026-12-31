import { useEffect, useState, type FormEvent } from 'react'
import { Check, Database, Globe, Radio, RotateCcw, Save, Timer } from 'lucide-react'
import { api, ApiError, type Branding } from '../api/client'
import AiSettings from './AiSettings'
import SettingsCard from './SettingsCard'
import { CameraSettings } from '../modules/Cameras'
import DeploymentSettings, {type Deployment, type Secrets} from './DeploymentSettings'
import { Empty, Heading, Logo } from '../components/Common'
import './settings.css'

interface Options extends Branding, Deployment {
  prefer_availability: boolean
  device_offline_seconds: number
  metric_stale_seconds: number
  ws_idle_refresh_seconds: number
}
interface RecordData { values: Options; defaults: Options; revision: string; configured: Secrets; web_restart: boolean }

const intervals = [
  ['device_offline_seconds', '节点离线超时', '按通信时间判断时，超过此时长未收到有效数据的节点显示为离线。'],
  ['metric_stale_seconds', '读数有效期', '超过此时长的读数不再参与总览均值和空间热力图。'],
  ['ws_idle_refresh_seconds', '空闲刷新间隔', '没有新消息时重新计算节点状态并推送快照。反向代理的超时应更长。'],
] as const

export default function Settings({refresh, onAiSaved}: {refresh: () => void; onAiSaved: () => void}) {
  const [record, setRecord] = useState<RecordData>()
  const [draft, setDraft] = useState<Options>()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    api<RecordData>('/settings', {signal: controller.signal}).then(data => {
      setRecord(data); setDraft(data.values); setError(''); setSaved('')
    }).catch(reason => { if (!controller.signal.aborted) setError(reason.message) })
    return () => controller.abort()
  }, [reload])

  const retry = <button type="button" className="secondary" onClick={() => setReload(n => n + 1)}>重新加载</button>
  if (!record || !draft) return <Empty message={error || '正在读取设置'} action={error && retry}/>
  const changed = (Object.keys(draft) as (keyof Options)[]).some(key => draft[key] !== record.values[key])
  function edit(values: Partial<Options>) {
    setSaved('')
    setDraft(current => current && {...current, ...values})
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!draft || !record || saving) return
    const shorter = draft.retention_days < record.values.retention_days
    if (shorter && !window.confirm(`确认将历史保留期从 ${record.values.retention_days} 天缩短至 ${draft.retention_days} 天？超期记录会被永久删除，请先备份。`)) return
    const mqtt = (Object.keys(draft) as (keyof Options)[]).some(key =>
      (key.startsWith('mqtt_') || key === 'telemetry_mode') && draft[key] !== record.values[key])
    setSaving(true); setSaved(''); setError('')
    try {
      const result = await api<RecordData>('/settings', {
        method: 'PUT', body: JSON.stringify({revision: record.revision, values: draft, confirm_retention: shorter}),
      })
      setRecord(result); setDraft(result.values); setSaved([mqtt && '采集器', result.web_restart && 'Web'].filter(Boolean).join('、') || 'live')
      document.title = result.values.web_title
      refresh()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '保存失败，请检查连接')
    } finally { setSaving(false) }
  }

  return <>
    <Heading label="管理控制台" title="系统设置" caption="网站与监控设置立即生效，连接参数在对应服务重启后应用。"/>
    <form id="system-settings-form" className="settings system-settings-form" onSubmit={submit}>
      <fieldset disabled={saving}>
        <SettingsCard title="网站标识" icon={<Globe size={18}/>}>
          <div className="site-config">
            <div className="brand-fields"><label>网站标题<input required maxLength={64} value={draft.web_title}
              onChange={e => edit({web_title: e.target.value})}/>
              <small>浏览器标签页和登录页公开显示，最多 64 个字符。</small>
            </label>
            <label>网站副标题<input maxLength={96} value={draft.web_subtitle} placeholder="留空隐藏"
              onChange={e => edit({web_subtitle: e.target.value})}/></label>
            <label>Logo 旁标题<input maxLength={64} value={draft.brand_title} placeholder="留空跟随网站标题"
              onChange={e => edit({brand_title: e.target.value})}/></label>
            </div>
            <div className="brand-preview"><Logo site={draft}/>
            <div className="tab-preview" aria-hidden="true">
              <span><Radio size={14}/><b>{draft.web_title.trim() || '网站标题'}</b>×</span>
            </div></div>
          </div>
        </SettingsCard>
        <DeploymentSettings draft={draft} configured={record.configured} edit={edit}/>
        <SettingsCard title="节点与实时数据" icon={<Timer size={18}/>}>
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
        </SettingsCard>
        <SettingsCard id="retention" title="历史数据" icon={<Database size={18}/>}>
          <div className="deployment-grid">
            <label>历史保留天数<input type="number" required min={1} step={1}
              value={Number.isNaN(draft.retention_days) ? '' : draft.retention_days}
              onChange={event => edit({retention_days: event.target.valueAsNumber})}/></label>
            <p>查询范围保存后立即调整。缩短期限后，清理任务将永久删除超期记录。延长期限无法恢复已删除的数据。</p>
          </div>
        </SettingsCard>
      </fieldset>
    </form>
    <CameraSettings/>
    <AiSettings onSaved={onAiSaved}/>
    <div className="settings-bottom">
      <div className="settings-actions">
        <button type="button" className="secondary" disabled={saving} onClick={() => edit(record.defaults)}><RotateCcw size={14}/>恢复默认值</button>
        <span role="status">{saved ? <><Check size={15}/>{saved === 'live' ? '已保存并生效' : '已保存，请重启' + saved}</> : changed ? '有未保存的修改' : ''}</span>
        <button type="submit" form="system-settings-form" className="primary" disabled={saving || !changed || !draft.web_title.trim()}><Save size={15}/>{saving ? '正在保存' : '保存设置'}</button>
      </div>
      {(record.web_restart || (saved && saved !== 'live')) && <p className="settings-note">
        在服务器执行 <code>systemctl --user restart zems.target</code> 后按新地址访问。手工运行时请重启对应进程。
      </p>}
      {error && <div role="alert" className="form-error">{error} {retry}</div>}
    </div>
  </>
}
