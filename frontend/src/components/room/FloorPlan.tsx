import { useEffect, useRef } from 'react'
import { Armchair, CircuitBoard, DoorOpen, Fan, Monitor, Server, Table2, Wind } from 'lucide-react'
import { ProbeLabel } from './ProbeLabel'
import { type Display, type Layout, type Reading, type RenderMode } from './model'
import { paintHeat, type Field } from './heatmap/field'

const icons = {door: DoorOpen, ac: Wind, rack: Server, switch: CircuitBoard, desk: Table2, chair: Armchair, kvm_cart: Monitor, fan: Fan}

export interface RoomViewProps {
  layout: Layout
  mode: RenderMode
  values: Map<number, Reading>
  display: Display
  field: Field | null
  height: number
  volume: boolean
  opacity: number
  now: string
}

export function FloorPlan({layout, mode, values, display, field, height, opacity, now}: RoomViewProps) {
  const {room, objects, probes} = layout
  const texture = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (texture.current && field) paintHeat(texture.current, room, field, height)
  }, [room, field, height])
  return <div className="floor-frame">
    <div className="floor-plan" style={{aspectRatio: room.width / room.depth}}>
      {mode === 'heat' && field && <canvas style={{opacity}} ref={texture} className="floor-heat" aria-hidden="true"/>}
      {objects.map(item => {
        const Icon = icons[item.kind]
        return <div key={item.id} className={'floor-item floor-' + item.kind} style={{
          left: 100 * item.x / room.width + '%', top: 100 * (1 - item.y / room.depth) + '%',
          width: 100 * item.width / room.width + '%', height: 100 * item.depth / room.depth + '%',
          transform: 'translate(-50%, -50%) rotate(' + item.rotation + 'deg)',
        }} title={item.name} aria-label={item.name}>
          <Icon size={15}/>
          {display.names && <span>{item.name}</span>}
        </div>
      })}
      {display.probes && probes.map(probe => <div key={probe.id} className="floor-probe" style={{
        left: 100 * probe.x / room.width + '%', top: 100 * (1 - probe.y / room.depth) + '%',
      }}>
        <ProbeLabel probe={probe} reading={values.get(probe.channel_id ?? -1)} display={display} now={now}/>
      </div>)}
    </div>
  </div>
}
