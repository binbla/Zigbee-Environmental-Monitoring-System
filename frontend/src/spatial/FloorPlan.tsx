import { Armchair, CircuitBoard, DoorOpen, Fan, Monitor, Server, Table2, Wind } from 'lucide-react'
import { renderedItem, type SceneProps } from './model'

const icons = {door: DoorOpen, ac: Wind, rack: Server, switch: CircuitBoard, desk: Table2, chair: Armchair, kvm_cart: Monitor, fan: Fan}

export function FloorPlan({space, markers = [], showNames = true, planLayer, onSelectItem}: SceneProps) {
  const {room, objects} = space
  return <div className="floor-frame">
    <div className="floor-plan" style={{aspectRatio: room.width / room.depth}}>
      {planLayer}
      {objects.map(renderedItem).map(item => {
        const Icon = icons[item.kind]
        // Keep the label in screen coordinates below the rotated footprint.
        const sideways = item.rotation % 180 !== 0
        const Item = onSelectItem ? 'button' : 'div'
        return <Item type={onSelectItem ? 'button' : undefined} onClick={() => onSelectItem?.(item)} key={item.id} className={'floor-item floor-' + item.kind} style={{
          left: 100 * item.x / room.width + '%', top: 100 * (1 - item.y / room.depth) + '%',
          width: 100 * (sideways ? item.depth : item.width) / room.width + '%',
          height: 100 * (sideways ? item.width : item.depth) / room.depth + '%',
          transform: 'translate(-50%, -50%)',
        }} title={item.name} aria-label={item.name}>
          <Icon size={15} style={{transform: `rotate(${item.rotation}deg)`}}/>
          {showNames && <span>{item.name}</span>}
        </Item>
      })}
      {markers.map(marker => <div key={marker.id} className="floor-marker" style={{
        left: 100 * marker.x / room.width + '%', top: 100 * (1 - marker.y / room.depth) + '%',
      }}>{marker.label}</div>)}
    </div>
  </div>
}
