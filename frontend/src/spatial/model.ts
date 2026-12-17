import type { ReactNode } from 'react'

export type ItemKind = 'door' | 'ac' | 'rack' | 'switch' | 'desk' | 'chair' | 'kvm_cart' | 'fan'
export type Rotation = 0 | 90 | 180 | 270
export interface Dimensions { name: string; width: number; depth: number; height: number }
export interface Position { x: number; y: number; z: number }
export interface RoomItem extends Position {
  id: string; kind: ItemKind; name: string; width: number; depth: number; height: number; rotation: Rotation
}
// Older pedestal fans have a height independent of the rotor diameter.
export function renderedItem(item: RoomItem): RoomItem {
  if (item.kind !== 'fan' || item.width === item.height) return item
  const diameter = Math.min(item.width, item.height)
  return {...item, width: diameter, height: diameter}
}

export const kindNames: Record<ItemKind, string> = {
  door: '门', ac: '空调', rack: '服务器机柜', switch: '交换机柜',
  desk: '桌子', chair: '椅子', kvm_cart: '移动 KVM', fan: '风扇',
}

export interface Space {
  room: Dimensions
  objects: RoomItem[]
}

export interface Marker extends Position {
  id: string
  color: string
  label: ReactNode
}

export interface SceneProps {
  space: Space
  markers?: Marker[]
  glass?: boolean
  showNames?: boolean
  sceneLayer?: ReactNode
  planLayer?: ReactNode
  onSelectItem?: (item: RoomItem) => void
}

export function point(room: Dimensions, location: Position): [number, number, number] {
  return [location.x - room.width / 2, location.z, room.depth / 2 - location.y]
}
