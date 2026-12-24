import type { Position, Space } from '../../spatial'
import { channelName, deviceName } from '../../format'
import type { Attribute, Snapshot, Status } from '../../api/client'

export type RenderMode = 'solid' | 'glass' | 'heat'
export interface Probe extends Position { id: string; name: string; channel_id: number | null }
export interface Layout extends Space { version: 2; probes: Probe[] }
export interface SavedRoom { revision: number; layout: Layout; source?: string | null }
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
  const fresh = (metric: Attribute) => {
    const stamp = metric.quality === 'reported' ? metric.observed_at : metric.received_at
    return !!(reading && reading.status === 'online' && stamp
      && metric.value !== null && metric.quality !== 'retained_snapshot'
      && Date.parse(now) - Date.parse(stamp) <= reading.staleMs)
  }
  return new Set(reading?.metrics.filter(fresh).map(metric => metric.measurement_type))
}
