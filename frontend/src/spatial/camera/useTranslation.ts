import { useEffect, useMemo } from 'react'
import { useFrame, useThree } from '@react-three/fiber'

const movementKeys = new Set(['KeyW', 'KeyA', 'KeyS', 'KeyD', 'Space', 'ShiftLeft', 'ShiftRight'])

export function useTranslation(move: (right: number, forward: number, up: number, delta: number) => void) {
  const canvas = useThree(state => state.gl.domElement)
  const invalidate = useThree(state => state.invalidate)
  const keys = useMemo(() => new Set<string>(), [])

  useEffect(() => {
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
      if (keys.delete(event.code) && keys.size) invalidate()
    }
    const events = new AbortController()
    const {signal} = events
    canvas.tabIndex = 0
    canvas.addEventListener('pointerdown', () => canvas.focus({preventScroll: true}), {signal})
    canvas.addEventListener('keydown', press, {signal})
    canvas.addEventListener('keyup', release, {signal})
    canvas.addEventListener('blur', stop, {signal})
    window.addEventListener('blur', stop, {signal})
    document.addEventListener('visibilitychange', stop, {signal})
    return () => {
      stop()
      events.abort()
    }
  }, [canvas, invalidate, keys])

  useFrame((_, delta) => {
    if (!keys.size) return
    const forward = Number(keys.has('KeyW')) - Number(keys.has('KeyS'))
    const right = Number(keys.has('KeyD')) - Number(keys.has('KeyA'))
    const up = Number(keys.has('Space')) - Number(keys.has('ShiftLeft') || keys.has('ShiftRight'))
    move(right, forward, up, Math.min(delta, .05))
    invalidate()
  }, -2)
}
