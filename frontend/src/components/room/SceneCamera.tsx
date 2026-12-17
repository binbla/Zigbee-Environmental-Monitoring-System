import { useLayoutEffect, useRef, type ComponentRef } from 'react'
import { useThree } from '@react-three/fiber'
import { OrbitControls } from '@react-three/drei'
import { useCameraMovement } from './useCameraMovement'
import type { Dimensions } from './model'

export type CameraView = 'overview' | 'top' | 'front' | 'side'

export function SceneCamera({room, view}: {room: Dimensions; view: CameraView}) {
  const controls = useRef<ComponentRef<typeof OrbitControls>>(null)
  useCameraMovement(controls)
  const camera = useThree(state => state.camera)
  const size = useThree(state => state.size)
  const invalidate = useThree(state => state.invalidate)
  const {width, depth, height} = room
  const distance = 2 * Math.hypot(width, depth, height)
  // Project the room bounds onto the two screen axes of each preset.
  const span = view === 'overview' ? (width + depth) / Math.SQRT2 : view === 'side' ? depth : width
  const rise = view === 'overview' ? (span + height) / Math.SQRT2 : view === 'top' ? depth : height
  const fit = Math.max(0.1, Math.min((size.width - 36) / span, (size.height - 96) / rise))
  const previousFit = useRef<number | null>(null)

  useLayoutEffect(() => {
    const orbit = controls.current!
    orbit.target.set(0, height / 2, 0)
    if (view === 'top') camera.position.set(0, 1, .00001)
    else if (view === 'front') camera.position.set(0, 0, 1)
    else if (view === 'side') camera.position.set(1, 0, 0)
    else camera.position.set(1, Math.SQRT2, 1)
    camera.position.setLength(distance).add(orbit.target)
    camera.far = distance * 4
    orbit.update()
    invalidate()
  }, [camera, view, distance, height, invalidate])

  useLayoutEffect(() => {
    // Keep the user's relative magnification when the viewport changes size.
    camera.zoom = previousFit.current ? camera.zoom * fit / previousFit.current : fit
    previousFit.current = fit
    camera.updateProjectionMatrix()
    invalidate()
  }, [camera, fit, invalidate])

  return <OrbitControls ref={controls} makeDefault enablePan screenSpacePanning zoomToCursor
    minPolarAngle={.00001} maxPolarAngle={Math.PI - .00001}
    enableDamping dampingFactor={.14} zoomSpeed={1.1} minZoom={fit / 5} maxZoom={fit * 16}/>
}
