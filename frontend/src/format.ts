import type { Attribute, Channel, Device, MetricKind, Period, Sensor, Status } from './api/client'

export const statuses: Record<Status, string> = { online: '在线', offline: '离线', unknown: '待确认' }
export const periods: { value: Period; label: string }[] = [
  { value: '15m', label: '15 分钟' }, { value: '1h', label: '1 小时' },
  { value: '6h', label: '6 小时' }, { value: '24h', label: '24 小时' },
  { value: '7d', label: '7 天' },
]

export const number = (value: number | null | undefined, digits = 1) =>
  value == null ? '—' : value.toFixed(digits)
export const deviceName = (device: Device) => device.name || ((device.model || 'Zigbee 节点') + ' · ' + device.ieee_address.slice(-4).toUpperCase())
export const channelName = (channel: Channel) => channel.name || '监测点 ' + channel.id
export const sensorName = (sensor: Sensor) => 'EP ' + sensor.endpoint_id
export const activeSensors = (device: Device) => device.channels.flatMap(channel => channel.sensors.filter(sensor => !sensor.retired_at))
export function readings(device: Device) {
  const result: Partial<Record<MetricKind, Attribute>> = {}
  for (const sensor of activeSensors(device)) {
    for (const metric of sensor.metrics) {
      if (metric.primary && metric.received_at && (!result[metric.measurement_type]?.received_at ||
          Date.parse(metric.received_at) > Date.parse(result[metric.measurement_type]!.received_at!))) {
        result[metric.measurement_type] = metric
      }
    }
  }
  return result
}
export function localTime(value: string | null | undefined, date = false) {
  if (!value) return '—'
  return new Intl.DateTimeFormat('zh-CN', {
    ...(date ? { month: '2-digit', day: '2-digit' } : {}),
    hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
  }).format(new Date(value))
}
export function age(value: string | null, now: string) {
  if (!value) return '尚无上报'
  const seconds = Math.max(0, Math.floor((Date.parse(now) - Date.parse(value)) / 1000))
  if (seconds < 10) return '刚刚'
  if (seconds < 60) return seconds + ' 秒前'
  if (seconds < 3600) return Math.floor(seconds / 60) + ' 分钟前'
  if (seconds < 86400) return Math.floor(seconds / 3600) + ' 小时前'
  return Math.floor(seconds / 86400) + ' 天前'
}
