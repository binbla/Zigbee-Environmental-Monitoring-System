import type { SpatialModel } from './field'

// Inverse distance squared in physical metres. Opacity is a display mask,
// independent of the estimate. Coincident samples have equal weight.
export const idw: SpatialModel = (points, radius) => (x, y, z) => {
  let total = 0, weighted = 0, nearest = Infinity, exact = 0, matches = 0
  for (const point of points) {
    const d2 = (x - point.x) ** 2 + (y - point.y) ** 2 + (z - point.z) ** 2
    nearest = Math.min(nearest, d2)
    if (d2 < 1e-12) {
      exact += point.value
      matches++
    } else {
      total += 1 / d2
      weighted += point.value / d2
    }
  }
  if (matches) return {value: exact / matches, alpha: 1}
  if (!total) return {value: 0, alpha: 0}
  const fade = Math.max(0, 1 - nearest / (radius * radius))
  return {value: weighted / total, alpha: fade * fade}
}
