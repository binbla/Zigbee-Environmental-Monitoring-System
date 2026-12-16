import type { History, MetricDefinition, Snapshot } from './client'

// During a rolling upgrade the old Web process can serve the new static bundle.
const legacy: Record<string, MetricDefinition> = {
  temperature: {key: 'temperature', label: '温度', unit: '°C', description: '空气温度', minimum: -40, maximum: 125,
    scale_min: 16, scale_max: 32, decimals: 1, heat_model: 'idw', sort_order: 10},
  humidity: {key: 'humidity', label: '相对湿度', unit: '% RH', description: '空气相对湿度', minimum: 0, maximum: 100,
    scale_min: 20, scale_max: 80, decimals: 1, heat_model: 'idw', sort_order: 20},
}

export function normalizeSnapshot(snapshot: Snapshot) {
  snapshot.metric_stale_seconds ??= 90 // Web versions before configurable freshness
  if (snapshot.catalog) return snapshot
  snapshot.catalog = Object.values(legacy)
  for (const device of snapshot.devices) for (const channel of device.channels) {
    for (const sensor of channel.sensors) for (const metric of sensor.metrics) {
      const definition = legacy[metric.measurement_type]
      metric.label = definition?.label ?? metric.measurement_type
      metric.decimals = definition?.decimals ?? 1
    }
  }
  return snapshot
}

export function normalizeHistory(history: History) {
  for (const series of history.series) {
    if (!series.label) Object.assign(series, legacy[series.measurement_type])
  }
  return history
}
