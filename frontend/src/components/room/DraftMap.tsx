import { useRef, type PointerEvent } from 'react'
import { LocateFixed } from 'lucide-react'
import { renderedItem, type RoomItem } from '../../spatial'
import type { Layout, Probe } from './model'

interface Drag {
  id: string
  pointer: number
  offsetX: number
  offsetY: number
}
type Member = Probe | RoomItem
const round = (value: number) => Math.round(value * 100) / 100
const clamp = (value: number, min: number, max: number) => Math.min(Math.max(min, max), Math.max(min, value))

export default function DraftMap({layout, scope, selected, select, move}: {
  layout: Layout; scope: 'objects' | 'probes'; selected: string
  select: (id: string) => void; move: (id: string, x: number, y: number) => void
}) {
  const panel = useRef<HTMLDivElement>(null)
  const drag = useRef<Drag | null>(null)
  const {room, objects, probes} = layout

  function coordinates(event: PointerEvent) {
    const bounds = panel.current!.getBoundingClientRect()
    return {x: (event.clientX - bounds.left) / bounds.width * room.width,
      y: (bounds.bottom - event.clientY) / bounds.height * room.depth}
  }
  function begin(event: PointerEvent<HTMLButtonElement>, item: Member) {
    if (event.button !== 0 || !panel.current) return
    const origin = coordinates(event)
    drag.current = {id: item.id, pointer: event.pointerId, offsetX: item.x - origin.x, offsetY: item.y - origin.y}
    event.currentTarget.setPointerCapture(event.pointerId)
    select(item.id)
  }
  function reposition(event: PointerEvent<HTMLButtonElement>, item: Member) {
    const interaction = drag.current
    if (!interaction || interaction.id !== item.id || interaction.pointer !== event.pointerId || !panel.current) return
    const origin = coordinates(event)
    const rotation = 'rotation' in item && item.rotation % 180 !== 0
    const dx = 'rotation' in item ? (rotation ? item.depth : item.width) / 2 : 0
    const dy = 'rotation' in item ? (rotation ? item.width : item.depth) / 2 : 0
    const x = clamp(round(origin.x + interaction.offsetX), dx, room.width - dx)
    const y = clamp(round(origin.y + interaction.offsetY), dy, room.depth - dy)
    move(item.id, x, y)
  }

  return <div className="draft-wrap"><div ref={panel} className="draft-plan" aria-label="布局拖动预览">
    {objects.map(renderedItem).map(item => {
      const styling = {
        left: 100 * item.x / room.width + '%', top: 100 * (1 - item.y / room.depth) + '%',
        width: 100 * item.width / room.width + '%', height: 100 * item.depth / room.depth + '%',
        transform: 'translate(-50%, -50%) rotate(' + item.rotation + 'deg)',
      }
      return scope === 'objects' ? <button type="button" className={'draft-item ' + (selected === item.id ? 'chosen' : '')}
        aria-label={'移动 ' + item.name} title={item.name} key={item.id} style={styling}
        onClick={() => select(item.id)} onPointerDown={event => begin(event, item)}
        onPointerMove={event => reposition(event, item)} onLostPointerCapture={() => {drag.current = null}}/>
        : <span className="draft-item fixed" key={item.id} style={styling}/>
    })}
    {probes.map(probe => {
      const styling = {left: 100 * probe.x / room.width + '%', top: 100 * (1 - probe.y / room.depth) + '%'}
      return scope === 'probes' ? <button type="button" className={'draft-probe ' + (selected === probe.id ? 'chosen' : '')}
        aria-label={'移动 ' + probe.name} title={probe.name} key={probe.id} style={styling}
        onClick={() => select(probe.id)} onPointerDown={event => begin(event, probe)}
        onPointerMove={event => reposition(event, probe)} onLostPointerCapture={() => {drag.current = null}}><LocateFixed size={14}/></button>
        : <span className="draft-probe fixed" key={probe.id} style={styling}><LocateFixed size={11}/></span>
    })}
  </div><p>拖动{scope === 'probes' ? '监测点' : '物件'}调整平面位置。高度在下方输入。</p></div>
}
