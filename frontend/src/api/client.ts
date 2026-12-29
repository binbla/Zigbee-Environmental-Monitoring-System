export type MetricKind = string
export interface MetricDefinition {
  key: string
  label: string
  description: string
  unit: string
  minimum: number
  maximum: number
  decimals: number
  scale_min: number
  scale_max: number
  heat_model: string | null
  sort_order: number
}
export type Status = 'online' | 'offline' | 'unknown'
export type Period = '15m' | '1h' | '6h' | '24h' | '7d' | '30d' | 'all'
export type Resource = 'devices' | 'channels'

export interface User { username: string; role: 'admin' | 'viewer' }
export interface Attribute {
  primary: boolean
  id: number
  label: string
  decimals: number
  measurement_type: MetricKind
  unit: string
  value: number | null
  quality: 'snapshot_unverified' | 'reported' | 'retained_snapshot' | null
  received_at: string | null
  observed_at: string | null
}
export interface Sensor {
  id: number
  device_id: number
  channel_id: number
  endpoint_id: number
  name: string | null
  discovered_at: string
  retired_at: string | null
  metrics: Attribute[]
}
export interface Channel {
  id: number
  device_id: number
  channel_id: number
  name: string | null
  description: string | null
  sensors: Sensor[]
}
export interface Device {
  id: number
  ieee_address: string
  name: string | null
  model: string | null
  manufacturer: string | null
  status: Status
  last_received_at: string | null
  discovered_at: string
  registered: boolean
  zigbee_alias: string | null
  channels: Channel[]
}
export interface Branding {
  web_title: string
  web_subtitle: string
  brand_title: string
}
export interface Snapshot extends Branding {
  catalog: MetricDefinition[]
  generated_at: string
  retention_days: number
  metric_stale_seconds: number
  room_probe_limit: number
  room_revision: number
  bridge: {state: Status; version: string | null}
  totals: Record<Status | 'devices' | 'channels' | 'sensors', number>
  ambient: Record<MetricKind, number | null>
  devices: Device[]
}
export type Point = [string, number, number, number, number]
export interface Statistics {
  count: number
  min: number
  max: number
  mean: number
  median: number
  deviation: number
  snapshot_count: number
  missing_rate: number | null
}
export interface Series {
  unit: string
  description: string
  sort_order: number
  metric_id: number
  label: string
  decimals: number
  measurement_type: MetricKind
  device_name: string | null
  ieee_address: string
  channel_name: string | null
  channel_id: number
  sensor_name: string | null
  endpoint_id: number
  bus: number
  points: Point[]
  stats: Statistics | null
}
export interface AverageSeries { measurement_type: MetricKind; unit: string; label: string; decimals: number; points: [string, number, number][] }
export interface History {
  from: string
  to: string
  bucket_seconds: number
  truncated: boolean
  series: Series[]
  averages?: AverageSeries[]
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch('/api/v1' + path, {
    ...options,
    headers: options.body ? { 'Content-Type': 'application/json', ...options.headers } : options.headers,
  })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    const detail = typeof body?.detail === 'string' ? body.detail
      : Array.isArray(body?.detail) && typeof body.detail[0]?.msg === 'string'
        ? body.detail[0].msg.replace(/^Value error, /, '') : '请求失败，请稍后重试'
    throw new ApiError(response.status, detail)
  }
  return response.json() as Promise<T>
}
