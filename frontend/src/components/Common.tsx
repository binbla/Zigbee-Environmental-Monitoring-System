import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { ArrowDownRight, ArrowUpRight, ChevronRight, CircuitBoard, Cpu, Layers3, PencilLine, Radio, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, type Branding, type MetricDefinition, type Channel, type Device, type Resource, type Snapshot, type Status } from '../api/client'
import { activeSensors, age, channelName, deviceName, number, readings, statuses } from '../format'

export function Logo({site}: {site?: Branding}) {
  const name = site?.brand_title || site?.web_title || 'ZEMS'
  const subtitle = site?.web_subtitle ?? '环境监测系统'
  return <div className="brand"><div className="brand-mark"><CircuitBoard size={23} strokeWidth={2.25}/></div>
    <div className="brand-text"><strong title={name}>{name}</strong>
      {subtitle && <small title={subtitle}>{subtitle}</small>}</div>
  </div>
}

export function StatusBadge({status}: {status: Status}) {
  return <span className={'badge ' + status}><i/>{statuses[status]}</span>
}

export function Heading({label, title, caption, children}: {
  label: string; title: string; caption: string; children?: ReactNode
}) {
  return <header className="page-heading">
    <div><div className="eyebrow"><span/>{label}</div><h1>{title}</h1><p>{caption}</p></div>
    {children && <div className="heading-actions">{children}</div>}
  </header>
}

export function Empty({message, action}: {message: string; action?: ReactNode}) {
  return <div className="empty"><Radio size={24}/><p>{message}</p>{action}</div>
}

function MonitoringPointRow({point, now, catalog}: {catalog: MetricDefinition[]; point: Channel; now: string}) {
  const sources = point.sensors.flatMap(sensor => sensor.metrics.filter(metric => metric.primary))
  const last = sources.map(metric => metric.received_at).filter((time): time is string => !!time).sort().at(-1)
  return <tr className="point-row">
    <td><Link className="device-link" to={'/channels/' + point.id}>
      <Layers3 size={15}/><strong>{channelName(point)}</strong>
    </Link></td>
    <td>监测点</td>
    <td>{point.sensors.filter(sensor => !sensor.retired_at).length} 个传感器</td>
    {catalog.map(entry => <td key={entry.key} className={'mono ' + (entry.key === 'temperature' ? 'temp-text' : 'humid-text')}>
        {number(sources.find(item => item.measurement_type === entry.key)?.value, entry.decimals)} <small>{entry.unit}</small>
      </td>)}
      <td className="received">{age(last || null, now)}</td>
    <td/>
  </tr>
}

function DeviceRows({device, now, expandable, catalog}: {catalog: MetricDefinition[]; device: Device; now: string; expandable: boolean}) {
  const [open, setOpen] = useState(false)
  const current = readings(device)
  const canExpand = expandable && device.channels.length > 0
  const toggle = () => setOpen(previous => !previous)
  return <tbody>
    <tr className={canExpand ? 'device-parent' : undefined} onClick={canExpand ? event => {
      if (!(event.target as Element).closest('a,button')) toggle()
    } : undefined}>
      <td><div className="device-row-title">
        {expandable && <button className="point-toggle" disabled={!canExpand}
          aria-expanded={canExpand && open} aria-label={(open ? '收起' : '展开') + deviceName(device) + '的监测点'}
          onClick={toggle}><ChevronRight size={15}/></button>}
        <Link className="device-link" to={'/devices/' + device.id}><span className="device-icon"><Cpu size={17}/></span>
          <span><strong>{deviceName(device)}</strong><small className="mono">{device.ieee_address}</small></span></Link>
      </div></td>
      <td><StatusBadge status={device.status}/></td>
      <td className="mono">{device.channels.length}<small className="sensor-count"> / {activeSensors(device).length} 传感器</small></td>
      {catalog.map(entry => <td key={entry.key} className={'mono ' + (entry.key === 'temperature' ? 'temp-text' : 'humid-text')}>
        {number(current[entry.key]?.value, entry.decimals)} <small>{entry.unit}</small>
      </td>)}
      <td className="received">{age(device.last_received_at, now)}</td>
      <td><Link className="icon-btn subtle" aria-label={'打开 ' + deviceName(device)} to={'/devices/' + device.id}><ChevronRight size={17}/></Link></td>
    </tr>
    {canExpand && open && device.channels.map(point => <MonitoringPointRow key={point.id} point={point} now={now} catalog={catalog}/>)}
  </tbody>
}

export function DeviceTable({snapshot, devices = snapshot.devices, expandable = false}: {
  snapshot: Snapshot; devices?: Device[]; expandable?: boolean
}) {
  if (devices.length === 0) return <Empty message="没有符合条件的设备"/>
  return <div className="table-scroll"><table className="device-table">
    <thead><tr><th>节点 / IEEE 地址</th><th>状态</th><th>监测点</th>{snapshot.catalog.map(entry => <th key={entry.key}>{entry.label}</th>)}<th className="received">最后接收</th><th aria-label="打开设备"/></tr></thead>
    {devices.map(device => <DeviceRows key={device.id} device={device} now={snapshot.generated_at} catalog={snapshot.catalog} expandable={expandable}/>)}
  </table></div>
}

export function EditName({kind, id, name, description, onSaved}: {
  kind: Resource; id: number; name: string | null; description?: string | null; onSaved: () => void
}) {
  const target = kind === 'channels' ? '监测点' : 'ESP 设备'
  const dialog = useRef<HTMLDialogElement>(null)
  const [value, setValue] = useState(name || '')
  const [notes, setNotes] = useState(description || '')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => { setValue(name || ''); setNotes(description || '') }, [name, description])
  async function save(event: FormEvent) {
    event.preventDefault()
    setSaving(true); setError('')
    try {
      await api('/resources/' + kind + '/' + id, {method: 'PATCH',
        body: JSON.stringify({name: value, ...(kind === 'channels' ? {description: notes} : {})})})
      dialog.current?.close()
      onSaved()
    } catch (reason) { setError(reason instanceof Error ? reason.message : '保存失败') }
    finally { setSaving(false) }
  }
  return <>
    <button className="secondary" onClick={() => dialog.current?.showModal()}><PencilLine size={15}/> 重命名{target}</button>
    <dialog ref={dialog} className="edit-dialog">
      <form onSubmit={save}>
        <div className="dialog-heading"><h2>重命名{target}</h2><button type="button" className="icon-btn" aria-label="关闭" onClick={() => dialog.current?.close()}><X size={18}/></button></div>
        <label>{target}名称<input maxLength={80} value={value} onChange={event => setValue(event.target.value)} placeholder={'输入' + target + '名称'} autoFocus/></label>
        {kind === 'channels' && <label>描述<textarea value={notes} onChange={event => setNotes(event.target.value)} maxLength={400} rows={3}/></label>}
        {error && <p role="alert" className="form-error">{error}</p>}
        <button className="primary" disabled={saving}>{saving ? '正在保存…' : '保存'}</button>
      </form>
    </dialog>
  </>
}

export function ChangeLabel({value, unit}: {value: number; unit: string}) {
  const Icon = value >= 0 ? ArrowUpRight : ArrowDownRight
  return <span className="delta"><Icon size={13}/>{value >= 0 ? '+' : ''}{number(value, 2)} {unit}</span>
}
