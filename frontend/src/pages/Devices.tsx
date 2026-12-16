import { useState } from 'react'
import { ArrowLeft, ArrowRight, Cpu, Layers3, Search } from 'lucide-react'
import { Link, Navigate, useParams } from 'react-router-dom'
import type { Channel, Device, Sensor, Status } from '../api/client'
import { DeviceTable, EditName, Empty, Heading, StatusBadge } from '../components/Common'
import { activeSensors, channelName, deviceName, localTime, number, sensorName } from '../format'
import type { PageProps } from './Dashboard'
import { HistoryView } from './HistoryPage'

type DeviceFilter = 'all' | Status
const filters: {value: DeviceFilter; label: string}[] = [
  {value: 'all', label: '全部'}, {value: 'online', label: '在线'},
  {value: 'offline', label: '离线'}, {value: 'unknown', label: '待确认'},
]

export function DeviceList({snapshot}: PageProps) {
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState<DeviceFilter>('all')
  const visible = snapshot.devices.filter(device => (filter === 'all' || device.status === filter) &&
    [deviceName(device), device.ieee_address, device.zigbee_alias || ''].join(' ').toLowerCase().includes(query.trim().toLowerCase()))
  return <>
    <Heading label="设备管理" title="设备节点" caption="查看 ESP 设备和监测点"/>
    <section className="panel device-panel">
      <div className="panel-heading listing-heading">
        <div className="segmented" aria-label="节点状态过滤">{filters.map(item =>
          <button key={item.value} aria-pressed={filter === item.value} className={filter === item.value ? 'selected' : ''}
            onClick={() => setFilter(item.value)}>{item.label} <span>{item.value === 'all' ? snapshot.totals.devices : snapshot.totals[item.value]}</span></button>)}</div>
        <label className="search"><Search size={16}/><input aria-label="搜索设备" value={query} onChange={event => setQuery(event.target.value)} placeholder="搜索名称或 IEEE 地址"/></label>
      </div>
      <DeviceTable snapshot={snapshot} devices={visible} expandable/>
    </section>
  </>
}

function SensorCard({sensor}: {sensor: Sensor}) {
  return <article className="tile">
    <div className="tile-top"><span className="device-icon"><Cpu size={18}/></span>
      <span><strong>{sensorName(sensor)}</strong><small>数据来源</small></span></div>
    <div className="tile-readings">{sensor.metrics.map(metric => <div key={metric.id}>
      <small>{metric.label}{metric.primary && ' · 绘图'}</small><b className={metric.measurement_type === 'temperature' ? 'temp-text' : 'humid-text'}>
        {number(metric.value, metric.decimals)} <small>{metric.unit}</small></b></div>)}
      {sensor.retired_at && <span className="mini-label">已退役</span>}
    </div>
  </article>
}

function ChannelCard({channel}: {channel: Channel}) {
  const count = channel.sensors.filter(sensor => !sensor.retired_at).length
  return <Link className="tile" to={'/channels/' + channel.id}>
    <div className="tile-top"><span className="device-icon"><Layers3 size={18}/></span>
      <span><strong>{channelName(channel)}</strong><small>{count} 个传感器</small></span>
      <ArrowRight size={16} className="tile-arrow"/></div>
    <div className="tile-readings">{channel.sensors.flatMap(sensor => sensor.metrics.filter(metric => metric.primary).map(metric =>
      <div key={metric.id}><small>{metric.label} · EP {sensor.endpoint_id}</small>
        <b>{number(metric.value, metric.decimals)} <small>{metric.unit}</small></b></div>))}</div>
    {channel.description && <p className="tile-caption">{channel.description}</p>}
  </Link>
}

function Back({to, children}: {to: string; children: React.ReactNode}) {
  return <Link to={to} className="back-link"><ArrowLeft size={15}/>{children}</Link>
}

export function DeviceDetail(props: PageProps) {
  const {id} = useParams()
  const device = props.snapshot.devices.find(item => item.id === Number(id))
  if (!device) return <Empty message="找不到这个设备" action={<Back to="/devices">返回设备列表</Back>}/>
  return <>
    <Back to="/devices">设备节点</Back>
    <Heading label="设备详情" title={deviceName(device)} caption={device.ieee_address}>
      <StatusBadge status={device.status}/>
      {props.isAdmin && <EditName kind="devices" id={device.id} name={device.name} onSaved={props.refresh}/>}
    </Heading>
    <section className="panel detail-meta">
      <div><small>型号 / 制造商</small><strong>{device.model || '—'} / {device.manufacturer || '—'}</strong></div>
      <div><small>最后接收</small><strong className="mono">{localTime(device.last_received_at, true)}</strong></div>
      <div><small>Zigbee2MQTT 名称</small><strong className="mono">{device.zigbee_alias || '—'}</strong></div>
      <div><small>组织结构</small><strong>{device.channels.length} 个监测点 · {activeSensors(device).length} 传感器</strong></div>
    </section>
    <section className="section-block"><h2><Layers3 size={18}/> 监测点</h2>
      {device.channels.length ? <div className="tiles">{device.channels.map(channel => <ChannelCard key={channel.id} channel={channel}/>)}</div>
        : <Empty message="等待发现监测点"/>}
    </section>
    <HistoryView {...props} scope={{device: device.id}}/>
  </>
}

function findHierarchy(devices: Device[], id: number, scope: 'channel' | 'sensor') {
  for (const device of devices) for (const channel of device.channels) {
    if (scope === 'channel' && channel.id === id) return {device, channel, sensor: null}
    if (scope === 'sensor') {
      const sensor = channel.sensors.find(item => item.id === id)
      if (sensor) return {device, channel, sensor}
    }
  }
  return null
}

export function ChannelDetail(props: PageProps) {
  const {id} = useParams()
  const match = findHierarchy(props.snapshot.devices, Number(id), 'channel')
  if (!match) return <Empty message="找不到这个监测点" action={<Back to="/devices">返回设备列表</Back>}/>
  const {device, channel} = match
  return <>
    <Back to={'/devices/' + device.id}>{deviceName(device)}</Back>
    <Heading label="监测点详情" title={channelName(channel)} caption={channel.description || deviceName(device)}>
      {props.isAdmin && <EditName kind="channels" id={channel.id} name={channel.name} description={channel.description} onSaved={props.refresh}/>}
    </Heading>
    <section className="section-block"><h2><Cpu size={18}/> 数据来源</h2>
      {channel.sensors.length ? <div className="tiles">{channel.sensors.map(sensor => <SensorCard key={sensor.id} sensor={sensor}/>)}</div>
        : <Empty message="等待发现传感器"/>}
    </section>
    <HistoryView {...props} scope={{channel: channel.id}}/>
  </>
}

export function SensorDetail(props: PageProps) {
  const {id} = useParams()
  const match = findHierarchy(props.snapshot.devices, Number(id), 'sensor')
  if (!match?.sensor) return <Empty message="找不到这个传感器" action={<Back to="/devices">返回设备列表</Back>}/>
  return <Navigate replace to={'/channels/' + match.channel.id}/>
}
