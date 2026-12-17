import { useEffect, useRef } from 'react'
import type { Dimensions } from '../../../spatial'
import { paintHeat, type Field } from './field'

export function PlanHeat({room, field, height, opacity}: {
  room: Dimensions; field: Field; height: number; opacity: number
}) {
  const texture = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (texture.current && field) paintHeat(texture.current, room, field, height)
  }, [room, field, height])
  return <canvas style={{opacity}} ref={texture} className="floor-heat" aria-hidden="true"/>
}
