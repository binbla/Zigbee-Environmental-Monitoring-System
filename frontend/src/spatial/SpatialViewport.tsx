import { Component, lazy, Suspense, useState, type ReactNode } from 'react'
import { Box, Crosshair, Map as MapIcon, ScanLine } from 'lucide-react'
import type { CameraMode, CameraView } from './camera/types'
import type { SceneProps } from './model'
import { FloorPlan } from './FloorPlan'
import './spatial.css'

const RoomScene = lazy(() => import('./RoomScene'))
const preference = 'zems-camera-mode'

function preferredCamera(): CameraMode {
  try {
    return localStorage.getItem(preference) === 'orbit' ? 'orbit' : 'fly'
  } catch {
    return 'fly'
  }
}

class SceneBoundary extends Component<{children: ReactNode; fallback: ReactNode}, {failed: boolean}> {
  state = {failed: false}
  static getDerivedStateFromError() { return {failed: true} }
  render() { return this.state.failed ? this.props.fallback : this.props.children }
}

export interface ViewportProps extends SceneProps {
  plan?: boolean
  onPlanChange?: (plan: boolean) => void
  legend?: ReactNode
}

export function SpatialViewport({plan: controlled, onPlanChange, legend, ...scene}: ViewportProps) {
  const [localPlan, setLocalPlan] = useState(() => window.matchMedia('(max-width: 640px)').matches)
  const plan = controlled ?? localPlan
  const [mode, setMode] = useState<CameraMode>(preferredCamera)
  const [reset, setReset] = useState(0)
  const [view, setView] = useState<CameraView>('overview')
  const flight = mode === 'fly'
  function orient(next: CameraView) {
    setView(next)
    setReset(value => value + 1)
  }
  function switchCamera(next: CameraMode) {
    setMode(next)
    orient('overview')
    try {
      localStorage.setItem(preference, next)
    } catch {
      // Embedded views may have storage disabled. Keep the in-memory selection.
    }
  }

  const flat = <FloorPlan {...scene}/>
  return <div className="room-viewport">
    <div className="room-stage-toolbar">
      {plan ? <span><ScanLine size={13}/>平面俯视</span> :
        <select className="scene-action camera-mode" aria-label="相机操作模式" value={mode}
          onChange={event => switchCamera(event.target.value as CameraMode)}>
          <option value="orbit">经典环绕</option>
          <option value="fly">自由飞行</option>
        </select>}
      <div>
        {!plan && <select className="scene-action" aria-label="切换相机视角" value=""
          onChange={event => orient(event.target.value as CameraView)}>
          <option value="" disabled>视角</option>
          <option value="overview">45° 总览</option>
          {flight && <option value="inside">进入室内</option>}
          <option value="top">顶视</option>
          <option value="front">正视</option>
          <option value="side">侧视</option>
        </select>}
        <button type="button" className="scene-action" onClick={() => {
          setLocalPlan(!plan)
          onPlanChange?.(!plan)
        }}>
          {plan ? <Box size={14}/> : <MapIcon size={14}/>} {plan ? '切换 3D' : '平面图'}
        </button>
        {!plan && <button type="button" className="scene-action" onClick={() => orient('overview')}
          title="重置视角" aria-label="重置视角"><Crosshair size={15}/></button>}
      </div>
    </div>
    {plan ? flat : <SceneBoundary fallback={flat} key={mode}>
      <Suspense fallback={flat}>
        <RoomScene {...scene} reset={reset} view={view} cameraMode={mode}/>
      </Suspense>
    </SceneBoundary>}
    {!plan && <div className="camera-hint">
      <span>{flight ? '点击后 WASD 移动 · 按住左键转头' : '点击后 WASD 平移 · 左键环绕'} · 右键平移 · 滚轮缩放</span>
      <span className="keyboard-hint">WASD {flight ? '移动 · 左键转头' : '平移 · 左键环绕'} · 空格上升 · Shift 下降 · Esc 退出</span>
      <span>单指{flight ? '转头' : '环绕'} · 双指平移或缩放</span>
    </div>}
    {legend && <div className="room-stage-footer">{legend}</div>}
  </div>
}
