import { useState, type FormEvent } from 'react'
import { CalendarRange, ChartNoAxesCombined, CircleHelp } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import type { History, Period } from '../api/client'
import { Heading } from '../components/Common'
import TrendPanel, { PeriodSelect } from '../components/Trends'
import { deviceName, number, channelName } from '../format'
import { useHistory } from '../hooks/useHistory'
import { latestReceived, type PageProps } from './Dashboard'

interface Scope { device?: number; channel?: number }
interface Custom { start: string; end: string }

function paramsFor(period: Period, scope: Scope, custom: Custom | null) {
  const params = new URLSearchParams({period, statistics: 'true'})
  for (const [key, id] of Object.entries(scope)) if (id) params.set(key + '_id', String(id))
  if (custom) for (const [key, value] of Object.entries(custom)) params.set(key, value)
  return params
}

function formatInput(timestamp: number) {
  const local = new Date(timestamp)
  local.setMinutes(local.getMinutes() - local.getTimezoneOffset())
  return local.toISOString().slice(0, 16)
}

function previousOf(data: History | null, days: number) {
  if (!data) return null
  const from = Date.parse(data.from)
  const length = Date.parse(data.to) - from
  const start = Math.max(from - length, Date.now() - days * 86400_000)
  if (start >= from) return null
  return {start: new Date(start).toISOString(), end: new Date(from).toISOString()}
}

export function HistoryView({snapshot, theme, connection, scope = {}, comparison = true}: PageProps & {
  scope?: Scope; comparison?: boolean
}) {
  const [period, setPeriod] = useState<Period>('1h')
  const [showCustom, setShowCustom] = useState(false)
  const [custom, setCustom] = useState<Custom | null>(null)
  const [compare, setCompare] = useState(false)
  const [from, setFrom] = useState(() => formatInput(Date.now() - 3600_000))
  const [to, setTo] = useState(() => formatInput(Date.now()))
  const [invalid, setInvalid] = useState('')
  const scopedDevices = snapshot.devices.filter(device => !scope.device || device.id === scope.device)
  const tail = scope.channel
    ? scopedDevices.flatMap(device => device.channels.filter(channel => !scope.channel || channel.id === scope.channel))
      .flatMap(channel => channel.sensors)
      .flatMap(sensor => sensor.metrics.filter(metric => metric.primary))
      .map(metric => metric.received_at).filter((value): value is string => !!value)
      .sort((a, b) => Date.parse(b) - Date.parse(a))[0] || null
    : latestReceived({...snapshot, devices: scopedDevices})
  const historyParams = paramsFor(period, scope, custom)
  const result = useHistory(historyParams, tail, connection)
  const previous = compare ? previousOf(result.data, snapshot.retention_days) : null
  // Keep the comparison range stable while the live current range moves.
  const baseline = previous && !custom ? {
    start: new Date(Math.floor(Date.parse(previous.start) / 60000) * 60000).toISOString(),
    end: new Date(Math.floor(Date.parse(previous.end) / 60000) * 60000).toISOString(),
  } : previous
  const compareResult = useHistory(paramsFor(period, scope, baseline), null, connection,
    !!(baseline && baseline.start < baseline.end), historyParams.toString())
  const rows = result.data?.series.filter(item => item.stats) || []

  function applyRange(event: FormEvent) {
    event.preventDefault()
    const start = Date.parse(from)
    const end = Date.parse(to)
    if (!Number.isFinite(start) || !Number.isFinite(end) || start >= end || end <= Date.now() - snapshot.retention_days * 86400_000) {
      setInvalid(`请选择最近 ${snapshot.retention_days} 天内的有效时间段`)
      return
    }
    setInvalid('')
    setCustom({start: new Date(start).toISOString(), end: new Date(end).toISOString()})
  }

  return <div className="history-stack">
    <div className="panel history-controls">
      <div className="control-title"><CalendarRange size={19}/><span>时间范围</span>
        {custom && <small className="active-range">自定义</small>}</div>
      <PeriodSelect days={snapshot.retention_days} value={period} onChange={value => {
        setPeriod(value); setCustom(null); setShowCustom(false)
      }}/>
      <button className={'secondary ' + (showCustom ? 'active' : '')} onClick={() => setShowCustom(value => !value)} aria-expanded={showCustom}>自定义</button>
      {comparison && <label className="toggle"><input type="checkbox" checked={compare} onChange={event => setCompare(event.target.checked)}/> 对照前一时段</label>}
      {showCustom && <form className="custom-range" onSubmit={applyRange}>
        <label>开始时间<input type="datetime-local" value={from} onChange={event => setFrom(event.target.value)} required/></label>
        <label>结束时间<input type="datetime-local" value={to} onChange={event => setTo(event.target.value)} required/></label>
        <button className="primary">应用</button>{invalid && <span role="alert" className="form-error">{invalid}</span>}
      </form>}
    </div>
    {compare && ((result.data && !previous) || compareResult.error) && <div className="note"><CircleHelp size={15}/> 保留窗口内没有可用的前一时段。</div>}
    <TrendPanel {...result} {...{historyParams, connection, theme}}
      comparison={compare ? compareResult.data : null} zoom/>
    <section className="panel">
      <div className="panel-heading"><div className="panel-title"><span className="heading-icon"><ChartNoAxesCombined size={17}/></span><div>
        <h2>区间统计</h2><p>基于区间内的原始观测记录</p>
      </div></div></div>
      {rows.length ? <div className="table-scroll"><table className="device-table stats-table">
        <thead><tr><th>节点 / 指标</th><th>记录数</th><th>最小</th><th>最大</th><th>平均</th><th>中位数</th><th>标准差</th><th>缺失率</th></tr></thead>
        <tbody>{rows.map(item => <tr key={item.metric_id}>
          <td><strong>{item.label + ' · ' + item.unit}</strong><small>{item.device_name || item.ieee_address} / {item.channel_name || '监测点 ' + item.channel_id} · EP {item.endpoint_id}</small></td>
          <td className="mono">{item.stats!.count}</td>
          {[item.stats!.min, item.stats!.max, item.stats!.mean, item.stats!.median, item.stats!.deviation].map((value, index) =>
            <td key={index} className="mono">{number(value, 2)}</td>)}
          <td className="mono">{item.stats!.missing_rate === null ? '—' : number(item.stats!.missing_rate * 100, 1) + '%'}</td>
        </tr>)}</tbody>
      </table></div> : <div className="plot-state small">当前时段暂无统计记录</div>}
      <p className="plot-notice">MQTT 状态快照按接收时间记录，无法据此计算真实采样缺失率。</p>
    </section>
  </div>
}

export default function HistoryPage(props: PageProps) {
  const [params, setParams] = useSearchParams()
  const channelId = Number(params.get('channel')) || props.snapshot.devices.flatMap(device => device.channels)
    .find(channel => channel.sensors.some(item => item.id === Number(params.get('sensor'))))?.id
  return <>
    <Heading label="历史分析" title="环境历史" caption={`查看指标曲线和区间统计，支持最近 ${props.snapshot.retention_days} 天`}/>
    <section className="panel history-controls filter-control"><label htmlFor="scope">测量范围</label>
      <select id="scope" value={channelId || ''} onChange={event =>
        setParams(event.target.value ? {channel: event.target.value} : {})}>
        <option value="">全部监测点</option>
        {props.snapshot.devices.flatMap(device => device.channels.map(channel =>
          <option key={channel.id} value={channel.id}>{deviceName(device)} / {channelName(channel)}</option>))}
      </select>
    </section>
    <HistoryView {...props} scope={{channel: channelId}}/>
  </>
}
