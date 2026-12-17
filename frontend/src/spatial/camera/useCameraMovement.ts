import { useEffect, useMemo, type RefObject } from 'react'
import { useThree } from '@react-three/fiber'
import { MathUtils, Vector3, type PerspectiveCamera } from 'three'

import { useTranslation } from './useTranslation'

const halfPi = Math.PI / 2

export function useCameraMovement(camera: PerspectiveCamera, scale: number, moved: RefObject<boolean>) {
  const canvas = useThree(state => state.gl.domElement)
  const invalidate = useThree(state => state.invalidate)

  const motion = useMemo(() => new Vector3(), [])
  const speed = MathUtils.clamp(scale * .32, 1.5, 14)

  useEffect(() => {
    const pointers = new Map<number, {x: number; y: number}>()
    const stop = () => {
      pointers.clear()
    }
    const down = (event: PointerEvent) => {
      if (event.button !== 0 && event.button !== 2) return
      canvas.setPointerCapture(event.pointerId)
      pointers.set(event.pointerId, {x: event.clientX, y: event.clientY})
    }
    const up = (event: PointerEvent) => pointers.delete(event.pointerId)
    const zoom = (factor: number) => {
      camera.zoom = MathUtils.clamp(camera.zoom * factor, .5, 8)
      camera.updateProjectionMatrix()
      moved.current = true
      invalidate()
    }
    const drag = (event: PointerEvent) => {
      const last = pointers.get(event.pointerId)
      if (!last) return
      const dx = event.clientX - last.x, dy = event.clientY - last.y
      if (!dx && !dy) return
      const unit = 1 / (canvas.clientHeight * camera.zoom)
      if (pointers.size === 1 && !(event.buttons & 2)) {
        // YXZ applies world yaw and local pitch without moving the eye or introducing roll.
        const {x, y} = camera.rotation
        camera.rotation.set(MathUtils.clamp(x - dy * unit * 2, -halfPi, halfPi), y - dx * unit * 2, 0, 'YXZ')
      } else {
        const other = [...pointers.values()].find(point => point !== last)
        if (other) {
          const before = Math.hypot(last.x - other.x, last.y - other.y)
          const after = Math.hypot(event.clientX - other.x, event.clientY - other.y)
          if (before > 1 && after > 1) zoom(after / before)
        }
        const step = unit * scale / pointers.size
        camera.translateX(-dx * step)
        camera.translateY(dy * step)
      }
      last.x = event.clientX
      last.y = event.clientY
      moved.current = true
      invalidate()
    }
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      zoom(Math.exp(-Math.sign(event.deltaY) * .12))
    }
    const events = new AbortController()
    const {signal} = events
    canvas.setAttribute('aria-label', '三维视图，按住左键转头，WASD 移动，空格上升，Shift 下降，Esc 退出')
    canvas.addEventListener('pointerdown', down, {signal})
    canvas.addEventListener('pointermove', drag, {signal})
    canvas.addEventListener('pointerup', up, {signal})
    canvas.addEventListener('pointercancel', up, {signal})
    canvas.addEventListener('lostpointercapture', up, {signal})
    canvas.addEventListener('wheel', wheel, {signal, passive: false})
    canvas.addEventListener('contextmenu', event => event.preventDefault(), {signal})
    canvas.addEventListener('blur', stop, {signal})
    window.addEventListener('blur', stop, {signal})
    document.addEventListener('visibilitychange', stop, {signal})
    return () => {
      stop()
      events.abort()
    }
  }, [camera, canvas, invalidate, moved, scale])

  useTranslation((right, forward, up, delta) => {
    motion.set(right, 0, -forward).applyQuaternion(camera.quaternion)
    motion.y += up
    if (motion.lengthSq() < 1e-10) return
    // Keep diagonal travel at a constant speed and ignore idle time before the first frame.
    motion.setLength(speed * delta)
    camera.position.add(motion)
    moved.current = true
  })
}
