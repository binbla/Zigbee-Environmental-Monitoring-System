import { useEffect, useMemo, useRef } from 'react'
import { LineChart } from 'echarts/charts'
import { DataZoomComponent, GridComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { ChartNoAxesCombined, Droplets, Thermometer } from 'lucide-react'
import type { History, MetricKind, Period, Point, Series } from '../api/client'
import { localTime, periods } from '../format'

use([LineChart, DataZoomComponent, GridComponent, TooltipComponent, CanvasRenderer])
const colors = ['#d3f879', '#f7a963', '#b69bf9', '#ec91aa']
const waterColors = ['#68d8ce', '#7ba8f4', '#b69bf9', '#f7a963']
const lightColors = ['#517c18', '#945016', '#7446a7', '#a53865']
const lightWaterColors = ['#13796c', '#315dae', '#7446a7', '#945016']

function pointsForChart(points: Point[], bucket: number, offset = 0) {
  const values: [number, number | null][] = []
  for (const [at, mean] of points) {
    const timestamp = Date.parse(at) + offset
    const previous = values.at(-1)?.[0]
    if (previous !== undefined && timestamp - previous > Math.max(bucket * 2.5, 15) * 1000) {
      values.push([previous + bucket * 1000, null])
    }
    values.push([timestamp, mean])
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

function Plot({definition, data, comparison, theme, zoom}: {
  definition: Series; data: History; comparison?: History | null; theme: string; zoom: boolean
}) {
  const {measurement_type: kind, label: title, unit, decimals} = definition
  const host = useRef<HTMLDivElement>(null)
  const chart = useRef<EChartsType | null>(null)
  const light = theme === 'light'
  const palette = kind === 'temperature' ? (light ? lightColors : colors) : (light ? lightWaterColors : waterColors)
  const lines = useMemo(() => data.series.filter(item => item.measurement_type === kind && item.points.length), [data, kind])
  const compareLines = useMemo(() => comparison?.series.filter(item => item.measurement_type === kind && item.points.length) || [], [comparison, kind])

  useEffect(() => {
    if (!host.current || !lines.length) return
    const instance = init(host.current, undefined, {renderer: 'canvas', devicePixelRatio: Math.min(devicePixelRatio, 2)})
    chart.current = instance
    const resize = new ResizeObserver(() => instance.resize())
    resize.observe(host.current)
    return () => { resize.disconnect(); instance.dispose(); chart.current = null }
  }, [Boolean(lines.length)])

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
        valueFormatter: (value: number) => typeof value === 'number' ? value.toFixed(decimals) + ' ' + unit : '—',
        axisPointer: {lineStyle: {color: label, type: 'dashed'}},
      },
      dataZoom: zoom ? [{type: 'inside', zoomOnMouseWheel: 'ctrl', moveOnMouseMove: true}, {
        type: 'slider', bottom: 4, height: 15, backgroundColor: 'transparent', borderColor: grid,
        fillerColor: palette[0] + '23', textStyle: {color: label}, brushSelect: false,
      }] : [],
      series: lineOptions,
    }, {replaceMerge: ['series']})
  }, [data, comparison, compareLines, lines, kind, palette, light, zoom, unit, decimals])

  const newest = lines.map(item => item.points.at(-1)?.[0]).filter(Boolean).sort().at(-1)
  const Icon = kind === 'temperature' ? Thermometer : kind === 'humidity' ? Droplets : ChartNoAxesCombined
  return <section className={'plot ' + kind}>
    <div className="plot-title" title={definition.description}><span><Icon size={15} />{title} <small>{unit}</small></span>
      {newest && <small className="mono">最近 {localTime(newest)}</small>}
    </div>
    {lines.length ? <div ref={host} role="img" aria-label={title + '历史趋势图'} className={'plot-canvas' + (zoom ? ' zoom' : '')} />
      : <div className="no-chart">这个时段没有{title}记录</div>}
    {(lines.length > 1 || compareLines.length > 0) && <div className="legend">
      {lines.map((item, index) => <span key={item.metric_id}><i style={{background: palette[index % palette.length]}}/>{seriesName(item)}</span>)}
      {compareLines.length > 0 && <span><i className="dash"/>前一时段</span>}
    </div>}
  </section>
}

export default function TrendPanel({data, comparison, error, loading, theme, zoom = false, actions, retry}: {
  data: History | null; comparison?: History | null; error: string; loading: boolean
  theme: string; zoom?: boolean; actions?: React.ReactNode; retry?: () => void
}) {
  const definitions = new Map<string, Series>()
  for (const series of data?.series || []) definitions.set(series.measurement_type, series)
  return <section className="panel trend-panel">
    <div className="panel-heading">
      <div className="panel-title"><span className="heading-icon"><ChartNoAxesCombined size={17} /></span><div>
        <h2>环境趋势</h2><p>{data ? '时间桶均值 · ' + data.bucket_seconds + ' 秒 / 桶' : '监测点指标'}</p>
      </div></div>
      {actions}
    </div>
    {error ? <div className="plot-state"><p>{error}</p><button className="secondary" onClick={retry}>重试</button></div>
      : loading || !data ? <div className="plot-state"><span className="loading-dot"/> 正在读取历史数据</div>
      : <>{[...definitions.values()].sort((a, b) => a.sort_order - b.sort_order).map(definition =>
          <Plot key={definition.measurement_type} definition={definition} data={data} comparison={comparison} theme={theme} zoom={zoom}/>)}
        {!definitions.size && <div className="plot-state">等待发现测量指标</div>}
        {data.truncated && <div className="plot-notice">最多展示 32 个指标，可选择单个监测点查看完整数据。</div>}</>}
  </section>
}
