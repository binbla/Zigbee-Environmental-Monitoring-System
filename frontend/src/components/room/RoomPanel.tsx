import { Component, lazy, Suspense, useEffect, useMemo, useState, type ReactNode } from 'react'
import { ArrowUpRight, Box, Crosshair, Flame, Layers3, LocateFixed, Map as MapIcon, PencilLine, ScanLine, Thermometer, Wind } from 'lucide-react'
import { Link } from 'react-router-dom'
import { api, type Snapshot } from '../../api/client'
import { localTime, number } from '../../format'
import type { CameraView } from './SceneCamera'
import { FloorPlan, type RoomViewProps } from './FloorPlan'
import { pointReadings, freshReadings, type Display, type RenderMode, type SavedRoom } from './model'
import { createField, models, type Sample } from './heatmap/field'
import './room.css'

const RoomScene = lazy(() => import('./RoomScene'))
const RoomEditor = lazy(() => import('./RoomEditor'))
const modes = [
  {id: 'solid', name: '实体', icon: Box},
  {id: 'glass', name: '透视', icon: Layers3},
  {id: 'heat', name: '热力', icon: Flame},
] as const
const layers = [
  {id: 'names', name: '显示名称'},
  {id: 'probes', name: '监测点标记'},
  {id: 'readings', name: '实时读数'},
] as const

class SceneBoundary extends Component<{children: ReactNode; fallback: ReactNode}, {failed: boolean}> {
  state = {failed: false}
  static getDerivedStateFromError() { return {failed: true} }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}

export default function RoomPanel({snapshot, isAdmin}: {snapshot: Snapshot; isAdmin: boolean}) {
  const [record, setRecord] = useState<SavedRoom | null>(null)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [mode, setMode] = useState<RenderMode>('glass')
  const [plan, setPlan] = useState(() => window.matchMedia('(max-width: 640px)').matches)
  const [reset, setReset] = useState(0)
  const [cameraView, setCameraView] = useState<CameraView>('overview')
  function orient(view: CameraView) {
    setCameraView(view)
    setReset(value => value + 1)
  }
  const [display, setDisplay] = useState<Display>({names: true, probes: true, readings: true})
  const [slice, setSlice] = useState<number | null>(null)
  const [editing, setEditing] = useState<SavedRoom | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    api<SavedRoom>('/room', {signal: controller.signal}).then(value => {
      setRecord(current => current && current.revision > value.revision ? current : value)
      setError('')
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '机房布局暂时无法读取')
    })
    return () => controller.abort()
  }, [snapshot.room_revision, reload])

  const values = useMemo(() => pointReadings(snapshot), [snapshot])
  const layout = record?.layout
  const height = layout ? Math.min(slice ?? layout.probes[0]?.z ?? 1.5, layout.room.height) : 0
  const [selected, setSelected] = useState('')
  const [volume, setVolume] = useState(true)
  const [opacity, setOpacity] = useState(.65)
  const [radius, setRadius] = useState(1)
  const options = snapshot.catalog.filter(item => models.has(item.heat_model || ''))
  const definition = options.find(item => item.key === selected) || options[0]
  const points: Sample[] = []
  if (layout && definition && mode === 'heat') for (const probe of layout.probes) {
    const reading = values.get(probe.channel_id ?? -1)
    if (!freshReadings(reading, snapshot.generated_at).has(definition.key)) continue
    const metric = reading?.metrics.find(item => item.measurement_type === definition.key)
    if (metric?.value != null) points.push({x: probe.x, y: probe.y, z: probe.z, value: metric.value})
  }
  // Snapshot heartbeats and unrelated metrics should not rebuild the voxel grid.
  const signature = JSON.stringify({definition, points})
  const field = useMemo(() => {
    const input = JSON.parse(signature)
    return input.definition ? createField(input.definition, input.points, radius) : null
  }, [signature, radius])
  const displayValues = useMemo(() => {
    if (mode !== 'heat' || !definition) return values
    return new Map([...values].map(([id, reading]) => [id, {
      ...reading, metrics: reading.metrics.filter(metric => metric.measurement_type === definition.key),
    }]))
  }, [values, mode, definition])
  const view: RoomViewProps | null = layout ? {
    layout, mode, values: displayValues, display, field, height, volume, opacity, now: snapshot.generated_at,
  } : null

  return <section className="panel room-panel" aria-label="机房空间视图">
    <div className="panel-heading room-heading">
      <div className="panel-title"><span className="heading-icon"><Box size={18}/></span><div>
        <h2>{layout?.room.name || '机房'}空间视图</h2><p>{layout ? layout.room.width + ' × ' + layout.room.depth + ' × ' + layout.room.height + ' m · 布局模型' : '45° 机房模型'}</p>
      </div></div>
      <div className="room-heading-actions">
        <div className="segmented room-modes" aria-label="空间显示模式">
          {modes.map(({id, name, icon: Icon}) => <button type="button" key={id} onClick={() => setMode(id)}
            aria-pressed={mode === id} className={mode === id ? 'selected' : ''}><Icon size={14}/>{name}</button>)}
        </div>
        {isAdmin && record && <button className="secondary" onClick={() => setEditing(record)}><PencilLine size={14}/> 布局编辑</button>}
      </div>
    </div>
    {view && layout ? <div className="room-body">
      <div className="room-viewport">
        <div className="room-stage-toolbar">
          <span><ScanLine size={13}/>{plan ? '平面俯视' : '自由视角'}</span>
          <div>
            {!plan && <select className="scene-action" aria-label="切换相机视角" value=""
              onChange={event => orient(event.target.value as CameraView)}>
              <option value="" disabled>视角</option>
              <option value="overview">45° 总览</option>
              <option value="top">顶视</option>
              <option value="front">正视</option>
              <option value="side">侧视</option>
            </select>}
            <button type="button" className="scene-action" onClick={() => setPlan(value => !value)}>
              {plan ? <Box size={14}/> : <MapIcon size={14}/>} {plan ? '切换 3D' : '平面图'}
            </button>
            {!plan && <button type="button" className="scene-action" onClick={() => orient('overview')}
              title="重置视角" aria-label="重置视角"><Crosshair size={15}/></button>}
          </div>
        </div>
        {plan ? <FloorPlan {...view}/> : <SceneBoundary fallback={<FloorPlan {...view}/>}>
          <Suspense fallback={<FloorPlan {...view}/>}>
            <RoomScene {...view} reset={reset} view={cameraView}/>
          </Suspense>
        </SceneBoundary>}
        {!plan && <div className="camera-hint">
          <span>点击后 WASD 移动 · 左键旋转 · 右键平移 · 滚轮缩放</span>
          <span className="keyboard-hint">WASD 移动 · 空格上升 · Shift 下降 · Esc 退出</span>
          <span>单指旋转 · 双指平移或缩放</span>
        </div>}
        <div className="room-stage-footer">
          <span><i className="scene-swatch racks"/> 服务器机柜</span>
          <span><i className="scene-swatch switches"/> 交换机柜</span>
          <span><Wind size={12}/> 空调</span>
          <span><LocateFixed size={12}/> 监测点</span>
        </div>
      </div>
      <aside className="room-sidebar">
        <div className="room-side-heading"><h3>实时监测点</h3><span>{layout.probes.length} 个</span></div>
        <div className="room-probe-list">
          {layout.probes.map(probe => {
            const reading = values.get(probe.channel_id ?? -1)
            const fresh = freshReadings(reading, snapshot.generated_at)
            const last = reading?.metrics.map(metric => metric.received_at).filter(Boolean).sort().at(-1)
            const live = fresh.size > 0
            const detail = <>
              <div className="room-probe-heading"><i className={live ? 'live' : ''}/><strong>{reading?.device || probe.name}</strong>
                <span>{number(probe.z, 2)} m</span>{reading && <ArrowUpRight size={13}/>}</div>
              {reading && <>
                <small className="mono">{[reading.name || probe.name, reading.reference].filter(Boolean).join(' · ')}</small>
                <div className="room-probe-readings">
                  {reading.metrics.map(metric => <strong key={metric.id} title={metric.label}
                    className={fresh.has(metric.measurement_type) ? 'reading-temp' : 'reading-stale'}>
                    {number(metric.value, metric.decimals)} <small>{metric.unit}</small>
                  </strong>)}
                </div>
                <small>{last ? (live ? '接收于 ' : '较早读数 ') + localTime(last) : '等待指标上报'}</small>
              </>}
            </>
            return reading ? <Link className="room-probe-card" to={'/channels/' + reading.channelId} key={probe.id}>{detail}</Link>
              : <div className="room-probe-card" key={probe.id}>{detail}</div>
          })}
          {layout.probes.length === 0 && <p className="room-hint">当前布局没有布点。</p>}
        </div>
        <div className="room-layers"><h3>场景标注</h3>{layers.map(layer => <label key={layer.id}>
          <input type="checkbox" checked={display[layer.id]} onChange={event =>
            setDisplay(value => ({...value, [layer.id]: event.target.checked}))}/>{layer.name}
        </label>)}</div>
        {mode === 'heat' && <div className="room-thermal">
          {definition ? <>
            <label>热力指标<select aria-label="热力指标" value={definition.key} onChange={event => setSelected(event.target.value)}>
              {options.map(item => <option key={item.key} value={item.key}>{item.label} · {item.unit}</option>)}
            </select></label>
            {!plan && <div className="segmented">
              <button className={volume ? 'selected' : ''} onClick={() => setVolume(true)}>三维体积</button>
              <button className={!volume ? 'selected' : ''} onClick={() => setVolume(false)}>水平切片</button>
            </div>}
            {(plan || !volume) && <>
              <label htmlFor="room-slice"><Thermometer size={14}/> 切片高度 <span>{number(height, 2)} m</span></label>
              <input id="room-slice" type="range" min={0} max={layout.room.height} step={0.05} value={height}
                onChange={event => setSlice(Number(event.target.value))}/>
            </>}
            <label htmlFor="radius">显示半径 <span>{radius.toFixed(1)} m</span></label>
            <input id="radius" type="range" min={.5} max={Math.ceil(Math.hypot(layout.room.width, layout.room.depth, layout.room.height)) + 1}
              step={.1} value={radius} onChange={event => setRadius(Number(event.target.value))}/>
            <label htmlFor="density">不透明度 <span>{Math.round(opacity * 100)}%</span></label>
            <input id="density" type="range" min={.05} max={1} step={.05} value={opacity} onChange={event => setOpacity(Number(event.target.value))}/>
            <div className="thermal-ramp"/><div className="thermal-ticks">
              <span>{definition.scale_min} {definition.unit}</span><span>{definition.scale_max} {definition.unit}</span>
            </div>
            <p className="room-hint">{points.length ? points.length + ' 个实测点 · IDW 空间估算' : '暂无有效的' + definition.label + '测点'}</p>
          </> : <p className="room-hint">等待可绘制的指标</p>}
        </div>}
      </aside>
    </div> : <div className="room-loading">
      {error ? <><span>{error}</span><button className="secondary" onClick={() => setReload(value => value + 1)}>重试</button></>
        : <><span className="loading-dot"/> 正在读取机房布局</>}
    </div>}
    {error && view && <p className="room-hint room-fetch-error" role="status">{error}</p>}
    {editing && <Suspense fallback={null}><RoomEditor probeLimit={snapshot.room_probe_limit} record={editing} readings={values} close={() => setEditing(null)}
      saved={value => {setRecord(value); setEditing(null)}}/></Suspense>}
  </section>
}
