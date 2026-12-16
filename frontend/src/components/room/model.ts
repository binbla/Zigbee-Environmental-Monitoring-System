import { channelName, deviceName } from '../../format'
import type { Attribute, Snapshot, Status } from '../../api/client'

export type RenderMode = 'solid' | 'glass' | 'heat'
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

export interface Probe extends Position { id: string; name: string; channel_id: number | null }
export interface Layout { version: 2; room: Dimensions; objects: RoomItem[]; probes: Probe[] }
export interface SavedRoom { revision: number; layout: Layout }
export interface Display { names: boolean; probes: boolean; readings: boolean }
export interface Reading {
  channelId: number
  device: string
  title: string
  reference: string
  staleMs: number
  status: Status
  name: string | null
  metrics: Attribute[]
}


export const kindNames: Record<ItemKind, string> = {
  door: '门', ac: '空调', rack: '服务器机柜', switch: '交换机柜',
  desk: '桌子', chair: '椅子', kvm_cart: '移动 KVM', fan: '风扇',
}

export function pointReadings(snapshot: Snapshot) {
  const values = new Map<number, Reading>()
  for (const device of snapshot.devices) for (const channel of device.channels) {
    const sources = channel.sensors.flatMap(sensor => sensor.metrics.filter(metric => metric.primary)
      .map(metric => ({metric, endpoint: sensor.endpoint_id})))
    const endpoints = [...new Set(sources.map(source => 'EP ' + source.endpoint))]
    values.set(channel.id, {
      channelId: channel.id, name: channel.name, device: deviceName(device), title: channelName(channel),
      reference: endpoints.join(' · '),
      staleMs: snapshot.metric_stale_seconds * 1000,
      status: device.status,
      metrics: sources.map(source => source.metric),
    })
  }
  return values
}

export function freshReadings(reading: Reading | undefined, now: string) {
  const fresh = (metric: Attribute | undefined) => !!(
    reading && reading.status === 'online' && metric?.received_at
    && metric.value !== null && metric.quality !== 'retained_snapshot'
    && Date.parse(now) - Date.parse(metric.received_at) <= reading.staleMs
  )
  return new Set(reading?.metrics.filter(fresh).map(metric => metric.measurement_type))
}
