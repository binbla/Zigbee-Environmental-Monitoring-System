import { useState } from 'react'
import { Activity, ArrowRight, CircuitBoard, Droplets, RadioTower, Thermometer, Timer, Wifi } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { MetricKind, Period, Snapshot } from '../api/client'
import { ChangeLabel, DeviceTable, Heading, StatusBadge } from '../components/Common'
import RoomPanel from '../components/room/RoomPanel'
import TrendPanel, { PeriodSelect } from '../components/Trends'
import { useHistory } from '../hooks/useHistory'
import { localTime, number } from '../format'

export interface PageProps {
  snapshot: Snapshot
  theme: string
  connection: number
  isAdmin: boolean
  refresh: () => void
}

export function latestReceived(snapshot: Snapshot) {
  return snapshot.devices.map(device => device.last_received_at).filter((value): value is string => !!value)
    .sort((a, b) => Date.parse(b) - Date.parse(a))[0] || null
}

export default function Dashboard({snapshot, theme, connection, isAdmin}: PageProps) {
  const [period, setPeriod] = useState<Period>('1h')
  const last = latestReceived(snapshot)
  const {data, loading, error, retry} = useHistory(new URLSearchParams({period}), last, connection)
  const {totals, ambient, bridge} = snapshot
  const hasSnapshots = snapshot.devices.some(device => device.channels.some(channel =>
    channel.sensors.some(sensor => !sensor.retired_at && sensor.metrics.some(metric => metric.quality?.includes('snapshot')))))
  const headCount = totals.devices
  const onlineAngle = headCount ? 360 * totals.online / headCount : 0
  const offlineAngle = headCount ? 360 * totals.offline / headCount : 0
  const delta = (kind: MetricKind) => {
    const points = data?.series.find(item => item.measurement_type === kind && item.points.length > 1)?.points
    return points ? points[points.length - 1][1] - points[0][1] : null
  }

  return <>
    <Heading label="环境总览" title="机房运行态势" caption="环境指标、节点状态与采集链路">
      <Link to="/history" className="secondary">查看历史 <ArrowRight size={16}/></Link>
    </Heading>

    <div className="kpis">
      {snapshot.catalog.map(({key: kind, label, unit, decimals, description}) => {
        const Icon = kind === 'temperature' ? Thermometer : kind === 'humidity' ? Droplets : Activity
        return <section key={kind} title={description} className={'kpi ' + kind}>
          <div className="kpi-top"><span className="kpi-icon"><Icon size={18}/></span><h2>平均{label}</h2></div>
          <div className="kpi-bottom"><strong>{number(ambient[kind], decimals)}<small>{unit}</small></strong>
            {delta(kind) !== null && <ChangeLabel value={delta(kind)!} unit={unit}/>}
          </div>
          <p>在线节点当前读数</p>
        </section>})}
      <section className="kpi availability">
        <div className="kpi-top"><span className="kpi-icon"><Wifi size={18}/></span><h2>在线节点</h2></div>
        <div className="kpi-bottom"><strong>{totals.online}<small>/ {headCount}</small></strong><StatusBadge status={bridge.state}/></div>
        <p>{totals.offline} 离线 <b>·</b> {totals.unknown} 待确认</p>
      </section>
      <section className="kpi endpoints">
        <div className="kpi-top"><span className="kpi-icon"><CircuitBoard size={18}/></span><h2>监测点</h2></div>
        <div className="kpi-bottom"><strong>{totals.channels}</strong><span className="mini-label">{totals.sensors} 个传感器</span></div>
        <p>覆盖 {headCount} 个 Zigbee 节点</p>
      </section>
    </div>

    <RoomPanel snapshot={snapshot} isAdmin={isAdmin}/>

    <div className="overview-grid">
      <TrendPanel {...{data, loading, error, retry, theme}}
        actions={<PeriodSelect days={snapshot.retention_days} value={period} onChange={setPeriod}/>}/>
      <aside className="side-stack">
        <section className="panel network-panel">
          <div className="panel-heading"><div className="panel-title"><span className="heading-icon"><RadioTower size={17}/></span>
            <div><h2>节点状态</h2><p>Zigbee 网络</p></div></div></div>
          <div className="network-body">
            <div className="network-ring" role="img" aria-label="节点状态分布"
              style={{background: 'conic-gradient(var(--lime) 0deg ' + onlineAngle + 'deg, var(--red) ' +
              onlineAngle + 'deg ' + (onlineAngle + offlineAngle) + 'deg, var(--track) ' +
              (onlineAngle + offlineAngle) + 'deg 360deg)'}}>
              <div><strong>{headCount}</strong><small>节点总数</small></div>
            </div>
            <div className="status-list">
              <div><i className="signal online"/><span>在线</span><strong>{totals.online}</strong></div>
              <div><i className="signal offline"/><span>离线</span><strong>{totals.offline}</strong></div>
              <div><i className="signal unknown"/><span>待确认</span><strong>{totals.unknown}</strong></div>
            </div>
          </div>
          <div className="network-footer"><span>Zigbee2MQTT {bridge.version || ''}</span><StatusBadge status={bridge.state}/></div>
        </section>
        <section className="panel pipeline">
          <div className="panel-heading"><div className="panel-title"><span className="heading-icon"><Activity size={17}/></span><div>
            <h2>数据采集</h2><p>{hasSnapshots ? 'MQTT 状态快照与历史留存' : 'MQTT 接收与历史留存'}</p>
          </div></div></div>
          <dl><div><dt><Activity size={15}/> 最近接收</dt><dd className="mono">{localTime(last)}</dd></div>
            <div><dt><Timer size={15}/> 历史保留</dt><dd>{snapshot.retention_days} 天</dd></div>
          </dl>
        </section>
      </aside>
    </div>

    <section className="panel device-panel">
      <div className="panel-heading"><div className="panel-title"><span className="heading-icon"><CircuitBoard size={17}/></span>
        <div><h2>设备概览</h2><p>各节点最近的指标观测</p></div></div>
        <Link className="text-link" to="/devices">全部设备 <ArrowRight size={15}/></Link></div>
      <DeviceTable snapshot={snapshot} devices={snapshot.devices.slice(0, 5)}/>
    </section>
  </>
}
