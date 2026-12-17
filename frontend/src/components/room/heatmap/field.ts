import type { MetricDefinition } from '../../../api/client'
import type { Dimensions, Position } from '../../../spatial'
import { idw } from './idw'

export interface Sample extends Position { value: number }
type Estimate = {value: number; alpha: number}
export type SpatialModel = (points: Sample[], radius: number) => (x: number, y: number, z: number) => Estimate
export const models = new Map<string, SpatialModel>([['idw', idw]])

export function createField(definition: MetricDefinition, points: Sample[], radius: number) {
  const model = models.get(definition.heat_model || '')
  if (!model || !points.length) return null
  return {definition, estimate: model(points, radius)}
}
export type Field = NonNullable<ReturnType<typeof createField>>

const ramp = [[50,169,239], [54,227,197], [212,248,114], [255,140,101]]

function pixel(field: Field, sample: Estimate, bytes: Uint8Array | Uint8ClampedArray, index: number) {
  const {scale_min, scale_max} = field.definition
  const t = Math.max(0, Math.min(1, (sample.value - scale_min) / (scale_max - scale_min))) * (ramp.length - 1)
  const left = Math.min(ramp.length - 2, Math.floor(t))
  for (let c = 0; c < 3; c++) {
    bytes[index + c] = Math.round(ramp[left][c] + (ramp[left + 1][c] - ramp[left][c]) * (t - left))
  }
  bytes[index + 3] = Math.round(255 * sample.alpha)
}

export function paintHeat(canvas: HTMLCanvasElement, room: Dimensions, field: Field, height: number) {
  const context = canvas.getContext('2d')
  if (!context) return
  const density = Math.min(32, 300 / Math.max(room.width, room.depth))
  canvas.width = Math.ceil(room.width * density)
  canvas.height = Math.ceil(room.depth * density)
  const image = context.createImageData(canvas.width, canvas.height)
  let index = 0
  for (let y = canvas.height - 1; y >= 0; y--) for (let x = 0; x < canvas.width; x++) {
    const sample = field.estimate((x + .5) * room.width / canvas.width, (y + .5) * room.depth / canvas.height, height)
    pixel(field, sample, image.data, index)
    index += 4
  }
  context.putImageData(image, 0, 0)
}

// Texture axes follow the layout (width, depth, height), with cell-centred samples.
export function voxelGrid(room: Dimensions, field: Field) {
  const density = Math.min(10, Math.cbrt(160000 / (room.width * room.height * room.depth)))
  const cells = (length: number) => Math.min(128, Math.max(4, Math.ceil(length * density)))
  const width = cells(room.width), depth = cells(room.depth), height = cells(room.height)
  const bytes = new Uint8Array(width * depth * height * 4)
  let index = 0
  for (let z = 0; z < height; z++) for (let y = 0; y < depth; y++) for (let x = 0; x < width; x++) {
    const sample = field.estimate((x + .5) * room.width / width, (y + .5) * room.depth / depth, (z + .5) * room.height / height)
    pixel(field, sample, bytes, index)
    index += 4
  }
  return {bytes, width, depth, height}
}
