import { useEffect, useMemo, type ComponentRef, type RefObject } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import type { OrbitControls } from '@react-three/drei'
import { Vector3 } from 'three'

const movementKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'Space', 'ShiftLeft', 'ShiftRight'])

export function useCameraMovement(controls: RefObject<ComponentRef<typeof OrbitControls> | null>) {
  const canvas = useThree(state => state.gl.domElement)
  const invalidate = useThree(state => state.invalidate)
  const keys = useMemo(() => new Set<string>(), [])
  const motion = useMemo(() => new Vector3(), [])

  useEffect(() => {
    const focus = () => canvas.focus({preventScroll: true})
    const stop = () => keys.clear()
    const press = (event: KeyboardEvent) => {
      if (event.code === 'Escape') {
        canvas.blur()
        return
      }
      if (event.altKey || event.ctrlKey || event.metaKey || event.isComposing || !movementKeys.has(event.code)) return
      event.preventDefault()
      if (!event.repeat) {
        keys.add(event.code)
        invalidate()
      }
    }
    const release = (event: KeyboardEvent) => {
      // Reawaken movement if opposing keys had cancelled each other.
      if (keys.delete(event.code) && keys.size) invalidate()
    }
    canvas.tabIndex = 0
    canvas.setAttribute('aria-label', '三维视图，WASD 移动，空格上升，Shift 下降，Esc 退出')
    canvas.addEventListener('pointerdown', focus)
    canvas.addEventListener('keydown', press)
    canvas.addEventListener('keyup', release)
    canvas.addEventListener('blur', stop)
    window.addEventListener('blur', stop)
    document.addEventListener('visibilitychange', stop)
    return () => {
      stop()
      canvas.removeEventListener('pointerdown', focus)
      canvas.removeEventListener('keydown', press)
      canvas.removeEventListener('keyup', release)
      canvas.removeEventListener('blur', stop)
      window.removeEventListener('blur', stop)
      document.removeEventListener('visibilitychange', stop)
    }
  }, [canvas, invalidate, keys])

  useFrame(({camera, size}, delta) => {
    const orbit = controls.current
    if (!orbit || !keys.size) return
    const forward = Number(keys.has('KeyW')) - Number(keys.has('KeyS'))
    const right = Number(keys.has('KeyD')) - Number(keys.has('KeyA'))
    const up = Number(keys.has('Space')) - Number(keys.has('ShiftLeft') || keys.has('ShiftRight'))
    // Yaw alone defines ground movement, including when looking straight down.
    const yaw = orbit.getAzimuthalAngle()
    const sin = Math.sin(yaw), cos = Math.cos(yaw)
    motion.set(right * cos - forward * sin, up, -right * sin - forward * cos)
    if (!motion.lengthSq()) return
    // The demand loop can be idle for seconds before the first key press.
    motion.setLength(.55 * size.height / camera.zoom * Math.min(delta, .05))
    camera.position.add(motion)
    orbit.target.add(motion)
    invalidate()
  }, -2)
}
