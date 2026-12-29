import { memo, useEffect, useMemo, useRef, useState } from 'react'
import { LineChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { ChartNoAxesCombined, Droplets, Thermometer } from 'lucide-react'
import type { History, Period, Point, Series, AverageSeries } from '../api/client'
import { localTime, periods } from '../format'
import { useHistory } from '../hooks/useHistory'
import CollectorPopover from './CollectorPopover'

use([LineChart, DataZoomComponent, GridComponent, TooltipComponent, CanvasRenderer])
const colors = ['#d3f879', '#f7a963', '#b69bf9', '#ec91aa']
const waterColors = ['#68d8ce', '#7ba8f4', '#b69bf9', '#f7a963']
const lightColors = ['#517c18', '#945016', '#7446a7', '#a53865']
const lightWaterColors = ['#13796c', '#315dae', '#7446a7', '#945016']

function pointsForChart(points: (Point | [string, number, number])[], bucket: number, offset = 0, counts = false) {
  const values: [number, number | null, number?][] = []
  for (const [at, mean, count] of points) {
    const timestamp = Date.parse(at) + offset
    const previous = values.at(-1)?.[0]
    if (previous !== undefined && timestamp - previous > bucket * 1.5 * 1000) {
      values.push([previous + bucket * 1000, null])
    }
    values.push(counts ? [timestamp, mean, count] : [timestamp, mean])
  }
  return values
}

function seriesName(item: Series) {
  return (item.device_name || item.ieee_address.slice(-4).toUpperCase()) + ' / ' + (item.channel_name || '监测点 ' + item.channel_id) + ' · EP ' + item.endpoint_id
}

export function PeriodSelect({ value, onChange, days }: {days: number; value: Period; onChange: (value: Period) => void}) {
  const choices = periods.filter(period => period.value !== '7d' || days >= 7)
  if (days >= 30) choices.push({value: '30d', label: '30 天'})
  if (![1, 7, 30].includes(days)) choices.push({value: 'all', label: days + ' 天'})
  return <div className="segmented" aria-label="历史范围">
    {choices.map(period => <button type="button" className={value === period.value ? 'selected' : ''}
      aria-pressed={value === period.value} key={period.value} onClick={() => onChange(period.value)}>{period.label}</button>)}
  </div>
}

const trendModes = [
  {value: 'collectors', label: '仅采集器'},
  {value: 'with-average', label: '显示平均值'},
  {value: 'average-only', label: '仅显示平均值'},
] as const
type TrendMode = typeof trendModes[number]['value']

function useSelectedAverages(data: History | null | undefined, historyParams: URLSearchParams, channelIds: number[], connection: number, enabled: boolean) {
  const params = new URLSearchParams(historyParams)
  params.delete('statistics')
  params.set('averages', 'true')
  params.set('average_only', 'true')
  for (const id of channelIds) params.append('average_channel_ids', String(id))
  // Rolling bounds change on refresh, while scope and collector selection stay the same.
  const viewKey = params.toString()
  if (data) {
    params.set('start', data.from)
    params.set('end', data.to)
  }
  const active = enabled && !!data && channelIds.length > 0
  const result = useHistory(params, null, connection, active, viewKey)
  // An older API can ignore average_only and return averages across the whole scope.
  const valid = result.data?.series.length === 0 && result.data.averages !== undefined
  return {
    data: active && valid ? result.data : null,
    loading: result.loading,
    error: active ? result.error || (result.data && !valid ? '当前服务不支持按所选采集器计算平均值' : '') : '',
    retry: result.retry,
  }
}

const Plot = memo(function Plot({definition, data, comparison, theme, zoom, hidden, showCollectors, average, comparisonAverage}: {
  definition: Pick<Series, 'measurement_type' | 'label' | 'unit' | 'decimals'> & {description?: string; sort_order?: number}
  data: History; comparison?: History | null; theme: string; zoom: boolean; hidden: Set<number>; showCollectors: boolean
  average: History | null; comparisonAverage: History | null
}) {
  const {measurement_type: kind, label: title, unit, decimals} = definition
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const light = theme === 'light'
  const palette = kind === 'temperature' ? (light ? lightColors : colors) : (light ? lightWaterColors : waterColors)
  const averageColor = light ? '#b12232' : '#fff176'
  const comparisonAverageColor = light ? '#3457a4' : '#9fcaff'
  const lines = useMemo(() => showCollectors ? data.series.filter(item => item.measurement_type === kind && item.unit === unit && item.points.length && !hidden.has(item.channel_id)) : [], [data, kind, unit, hidden, showCollectors])
  const compareLines = useMemo(() => showCollectors ? comparison?.series.filter(item => item.measurement_type === kind && item.unit === unit && item.points.length && !hidden.has(item.channel_id)) || [] : [], [comparison, kind, unit, hidden, showCollectors])

  const avg = average?.averages?.find(item => item.measurement_type === kind && item.unit === unit && item.points.length)
  const compareAvg = comparisonAverage?.averages?.find(item => item.measurement_type === kind && item.unit === unit && item.points.length)
  const hasLines = !!(lines.length || compareLines.length || avg || compareAvg)

  useEffect(() => {
    if (!host.current || !hasLines) return
    const instance = init(host.current, undefined, {renderer: 'canvas', devicePixelRatio: Math.min(devicePixelRatio, 2)})
    chart.current = instance
    const resize = new ResizeObserver(() => instance.resize())
    resize.observe(host.current)
    return () => { resize.disconnect(); instance.dispose(); chart.current = null }
  }, [hasLines])

  useEffect(() => {
    const instance = chart.current
    if (!instance) return
    const grid = light ? '#dae5da' : '#2c392f'
    const label = light ? '#536756' : '#849789'
    const offset = comparison ? Date.parse(data.from) - Date.parse(comparison.from) : 0
    const lineOptions = [
      ...lines.map((item, index) => ({item, color: palette[index % palette.length], previous: false})),
      ...compareLines.map((item, index) => ({item, color: palette[index % palette.length], previous: true})),
    ].map(({item, color, previous}) => ({
      id: item.metric_id + (previous ? '-compare' : '-current'),
      name: seriesName(item) + (previous ? ' · 对照' : ''),
      type: 'line', showSymbol: item.points.length === 1, symbolSize: 5, animation: false,
      smooth: 0.18, lineStyle: {width: previous ? 1.4 : 2, color, type: previous ? 'dashed' : 'solid', opacity: previous ? 0.7 : 1},
      itemStyle: {color}, connectNulls: false,
      areaStyle: previous ? undefined : {color: {type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
        colorStops: [{offset: 0, color: color + '42'}, {offset: 1, color: color + '02'}]}},
      data: pointsForChart(item.points, (previous && comparison ? comparison : data).bucket_seconds, previous ? offset : 0),
    }))
    for (const [item, history, previous] of [[avg, average, false], [compareAvg, comparisonAverage, true]] as const) {
      if (!item || !history) continue
      const color = previous ? comparisonAverageColor : averageColor
      lineOptions.push({
        id: 'average-' + (previous ? 'compare' : 'current'), name: '平均值' + (previous ? ' · 对照' : ''),
        type: 'line', showSymbol: true, symbolSize: previous ? 2 : 4, animation: false, smooth: 0.18,
        lineStyle: {width: previous ? 2 : 3, color, type: previous ? 'dashed' : 'solid', opacity: 1},
        itemStyle: {color}, connectNulls: false, areaStyle: undefined,
        data: pointsForChart(item.points, history.bucket_seconds,
          previous ? Date.parse(data.from) - Date.parse(history.from) : 0, true),
      })
    }
    instance.setOption({
      animation: false,
      grid: {left: 42, right: 12, top: 10, bottom: zoom ? 46 : 31},
      xAxis: {
        type: 'time', min: Date.parse(data.from), max: Date.parse(data.to), splitNumber: 5,
        axisLine: {lineStyle: {color: grid}}, axisTick: {show: false},
        axisLabel: {color: label, fontSize: 10, hideOverlap: true, fontFamily: 'monospace',
          formatter: (value: number) => Date.parse(data.to) - Date.parse(data.from) > 86400000
            ? new Date(value).toLocaleDateString('zh-CN', {month: '2-digit', day: '2-digit'})
            : new Date(value).toLocaleTimeString('zh-CN', {hour: '2-digit', minute: '2-digit', hour12: false})},
      },
      yAxis: {type: 'value', scale: true, splitNumber: 3, minInterval: 10 ** -decimals,
        axisLabel: {color: label, fontSize: 10, fontFamily: 'monospace', formatter: (value: number) => value.toFixed(decimals)},
        splitLine: {lineStyle: {color: grid, type: 'dashed'}}},
      tooltip: {
        trigger: 'axis', confine: true, renderMode: 'richText', backgroundColor: light ? '#fff' : '#19251e',
        borderColor: grid, textStyle: {color: light ? '#23382a' : '#e5efe5', fontSize: 11},
        formatter: (items: {seriesName: string; value: [number, number | null, number?]}[]) => items.map(item => item.seriesName + ': ' + (item.value[1] == null ? '—' : item.value[1].toFixed(decimals) + ' ' + unit) + (item.value[2] == null ? '' : '（' + item.value[2] + ' 个采集器）')).join('\n'),
        axisPointer: {lineStyle: {color: label, type: 'dashed'}},
      },
      dataZoom: zoom ? [{type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: true}, {
        type: 'slider', bottom: 4, height: 15, backgroundColor: 'transparent', borderColor: grid,
        fillerColor: palette[0] + '23', textStyle: {color: label}, brushSelect: false,
      }] : [],
      series: lineOptions,
    }, {replaceMerge: ['series']})
  }, [data, comparison, compareLines, lines, kind, palette, light, zoom, unit, decimals, average, comparisonAverage, avg, compareAvg, averageColor, comparisonAverageColor])

  const newest = lines.map(item => item.points.at(-1)?.[0]).filter(Boolean).sort().at(-1)
  const Icon = kind === 'temperature' ? Thermometer : kind === 'humidity' ? Droplets : ChartNoAxesCombined
  return <section className={'plot ' + kind}>
    <div className="plot-title" title={definition.description}><span><Icon size={15} />{title} <small>{unit}</small></span>
      {newest && <small className="mono">最近 {localTime(newest)}</small>}
    </div>
    {hasLines ? <div ref={host} role="img" aria-label={title + '历史趋势图'} className={'plot-canvas' + (zoom ? ' zoom' : '')} />
      : <div className="no-chart">当前选择没有{title}记录</div>}
    {(lines.length > 1 || compareLines.length > 0 || avg || compareAvg) && <div className="legend">
      {lines.map((item, index) => <span key={item.metric_id}><i style={{background: palette[index % palette.length]}}/>{seriesName(item)}</span>)}
      {avg && <span><i style={{background: averageColor}}/>平均值</span>}
      {compareAvg && <span><i className="dash" style={{borderColor: comparisonAverageColor}}/>平均值 · 对照</span>}
      {compareLines.length > 0 && <span><i className="dash"/>前一时段</span>}
    </div>}
  </section>
})

function metricKey(item: Pick<Series, 'measurement_type' | 'unit'>) {
  return JSON.stringify([item.measurement_type, item.unit])
}

export default function TrendPanel({data, comparison, error, loading, theme, zoom = false, actions, retry, historyParams, connection}: {
  data: History | null; comparison?: History | null; error: string; loading: boolean
  theme: string; zoom?: boolean; actions?: React.ReactNode; retry?: () => void
  historyParams: URLSearchParams; connection: number
}) {
  const [mode, setMode] = useState<TrendMode>('collectors')
  const [selection, setSelection] = useState<{defaultVisible: boolean; exceptions: Set<number>}>(() => ({defaultVisible: true, exceptions: new Set()}))
  const [query, setQuery] = useState('')
  const currentSeries = data?.series
  const comparisonSeries = comparison?.series
  const items = useMemo(() => {
    const channels = new Map<number, Series>()
    for (const item of [...(currentSeries || []), ...(comparisonSeries || [])]) channels.set(item.channel_id, item)
    return [...channels.values()]
  }, [currentSeries, comparisonSeries])
  const hidden = useMemo(() => new Set(items.filter(item =>
    selection.defaultVisible === selection.exceptions.has(item.channel_id)).map(item => item.channel_id)), [items, selection])
  const selectedIds = items.filter(item => !hidden.has(item.channel_id)).map(item => item.channel_id).sort((a, b) => a - b)
  const showAverage = mode !== 'collectors'
  const showCollectors = mode !== 'average-only'
  const average = useSelectedAverages(data, historyParams, selectedIds, connection, showAverage)
  const comparisonAverage = useSelectedAverages(comparison, historyParams, selectedIds, connection, showAverage)
  const averageLoading = average.loading || comparisonAverage.loading
  const groups = new Map<string, Series[]>()
  for (const item of items.filter(item => seriesName(item).toLowerCase().includes(query.toLowerCase()))) {
    const group = item.ieee_address
    groups.set(group, [...(groups.get(group) || []), item])
  }
  const details = new Map<string, Series>()
  for (const item of [...(currentSeries || []), ...(comparisonSeries || [])]) {
    if (!details.has(metricKey(item))) details.set(metricKey(item), item)
  }
  const definitions = new Map<string, Series | AverageSeries>(showCollectors ? details : undefined)
  const averageSeries = [...(average.data?.averages || []), ...(comparisonAverage.data?.averages || [])].filter(item => item.points.length)
  for (const item of averageSeries) {
    const key = metricKey(item)
    if (!definitions.has(key)) definitions.set(key, details.get(key) ?? item)
  }
  const charts = [...definitions.entries()].sort(([aKey, a], [bKey, b]) =>
    ('sort_order' in a ? a.sort_order : Infinity) - ('sort_order' in b ? b.sort_order : Infinity) || aKey.localeCompare(bKey))
  return <section className="panel trend-panel">
    <div className="panel-heading">
      <div className="panel-title"><span className="heading-icon"><ChartNoAxesCombined size={17} /></span><div>
        <h2>环境趋势</h2><p>{data ? '时间桶均值 · ' + data.bucket_seconds + ' 秒 / 桶' : '监测点指标'}</p>
      </div></div>
      {actions}
    </div>
    <div className="trend-controls">
      <CollectorPopover label={`采集器 ${selectedIds.length}/${items.length}`}>
        <input type="search" aria-label="搜索采集器" placeholder="搜索设备或采集器" value={query} onChange={event => setQuery(event.target.value)}/>
          <div><button type="button" className="secondary" onClick={() => setSelection({defaultVisible: true, exceptions: new Set()})}>全选</button> <button type="button" className="secondary" onClick={() => setSelection({defaultVisible: false, exceptions: new Set()})}>全不选</button></div>
          {!groups.size && <p className="muted">{items.length ? '没有匹配的采集器' : '暂无可选采集器'}</p>}
          <div className="trend-picker-list">{[...groups.entries()].map(([group, entries]) => <div key={group}><strong>{entries[0].device_name || group}</strong>{entries.map(item => <div key={item.channel_id} className="trend-picker-row">
            <label><input type="checkbox" checked={!hidden.has(item.channel_id)} onChange={event => setSelection(old => { const next = new Set(old.exceptions); if (event.target.checked === old.defaultVisible) next.delete(item.channel_id); else next.add(item.channel_id); return {...old, exceptions: next} })}/> {seriesName(item)}</label>
            <button type="button" className="secondary" onClick={() => setSelection({defaultVisible: false, exceptions: new Set([item.channel_id])})}>只看此项</button>
          </div>)}</div>)}</div>
      </CollectorPopover>
      <select aria-label="曲线显示" value={mode} onChange={event => setMode(event.target.value as TrendMode)}>
        {trendModes.map(option => <option key={option.value} value={option.value}>{option.label}</option>)}
      </select>
    </div>
    {error ? <div className="plot-state"><p>{error}</p><button className="secondary" onClick={retry}>重试</button></div>
      : loading || !data ? <div className="plot-state"><span className="loading-dot"/> 正在读取历史数据</div>
      : <>{!selectedIds.length && (showAverage || items.length > 0)
        ? <div className="plot-state" role="status">{showAverage ? '请选择至少一个采集器以显示平均值' : '请选择至少一个采集器以显示曲线'}</div>
        : <>{averageLoading && <div className="plot-notice" role="status">正在读取平均值</div>}
          {([[average, '当前时段'], [comparisonAverage, '对照时段']] as const).map(([result, label]) => result.error &&
            <div className="plot-state" key={label}><p role="alert">{label}平均值读取失败：{result.error}</p><button className="secondary" onClick={result.retry}>重试</button></div>)}
          {charts.map(([key, definition]) =>
            <Plot key={key} definition={definition} data={showCollectors ? data : average.data || data}
              comparison={showCollectors ? comparison : comparisonAverage.data} theme={theme} zoom={zoom} hidden={hidden}
              showCollectors={showCollectors} average={average.data} comparisonAverage={comparisonAverage.data}/>)}
          {!definitions.size && !averageLoading && !average.error && !comparisonAverage.error &&
            <div className="plot-state">{showAverage ? '当前选择没有平均值记录' : '等待发现测量指标'}</div>}</>}
        {data.truncated && <div className="plot-notice">最多展示 32 个指标，可选择单个监测点查看完整数据。</div>}</>}
  </section>
}
