import { useEffect, useMemo } from 'react'
import { useThree } from '@react-three/fiber'
import { CanvasTexture, DoubleSide, SRGBColorSpace } from 'three'
import type { Dimensions } from '../../../spatial'
import { paintHeat, type Field } from './field'
import HeatVolume from './HeatVolume'

function HeatPlane({room, field, height, opacity}: {room: Dimensions; field: Field; height: number; opacity: number}) {
  const canvas = useMemo(() => document.createElement('canvas'), [])
  const texture = useMemo(() => new CanvasTexture(canvas), [canvas])
  const invalidate = useThree(state => state.invalidate)
  useEffect(() => {
    paintHeat(canvas, room, field, height)
    texture.colorSpace = SRGBColorSpace
    texture.needsUpdate = true
    invalidate()
  }, [canvas, room, field, height, texture, invalidate])
  useEffect(() => () => texture.dispose(), [texture])
  return <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, Math.max(.01, height), 0]}>
    <planeGeometry args={[room.width, room.depth]}/>
    <meshBasicMaterial map={texture} opacity={opacity} transparent depthWrite={false} toneMapped={false} side={DoubleSide}/>
  </mesh>
}

export default function HeatLayer(props: {
  field: Field; room: Dimensions; height: number; opacity: number; volume: boolean
}) {
  return props.volume ? <HeatVolume {...props}/> : <HeatPlane {...props}/>
}
