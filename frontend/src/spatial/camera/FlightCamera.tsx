import { useLayoutEffect, useRef } from 'react'
import { useThree } from '@react-three/fiber'
import { Vector3, type PerspectiveCamera } from 'three'
import { useCameraMovement } from './useCameraMovement'
import type { Dimensions } from '../model'

import type { CameraView } from './types'

export function FlightCamera({room, view}: {room: Dimensions; view: CameraView}) {
  const camera = useThree(state => state.camera) as PerspectiveCamera
  const size = useThree(state => state.size)
  const invalidate = useThree(state => state.invalidate)
  const {width, depth, height} = room
  const moved = useRef(false)
  useCameraMovement(camera, Math.hypot(width, depth, height), moved)

  useLayoutEffect(() => {
    if (moved.current || !size.width || !size.height) return
    camera.rotation.order = 'YXZ'
    camera.zoom = 1
    camera.aspect = size.width / size.height
    camera.updateProjectionMatrix()
    if (view === 'inside') {
      camera.position.set(0, Math.min(1.6, height * .75), depth * .4)
      camera.rotation.set(0, 0, 0)
    } else {
      const pitch = view === 'top' ? -Math.PI / 2 : view === 'overview' ? -Math.PI / 4 : 0
      const yaw = view === 'side' ? Math.PI / 2 : view === 'overview' ? Math.PI / 4 : 0
      camera.rotation.set(pitch, yaw, 0)
      // Fit all eight corners with space for the toolbar and legend.
      const inverse = camera.quaternion.clone().invert()
      const tan = Math.tan(camera.fov * Math.PI / 360)
      const horizontal = tan * camera.aspect * Math.max(.6, 1 - 36 / size.width)
      const vertical = tan * Math.max(.6, 1 - 96 / size.height)
      let distance = 0
      for (const x of [-width, width]) for (const y of [-height, height]) for (const z of [-depth, depth]) {
        const corner = new Vector3(x, y, z).multiplyScalar(.5).applyQuaternion(inverse)
        distance = Math.max(distance, corner.z + Math.max(Math.abs(corner.x) / horizontal, Math.abs(corner.y) / vertical))
      }
      camera.position.set(0, 0, distance).applyQuaternion(camera.quaternion)
      camera.position.y += height / 2
    }
    invalidate()
  }, [camera, view, width, depth, height, size.width, size.height, invalidate])

  return null
}
