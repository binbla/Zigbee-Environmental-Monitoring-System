import { normalizeSnapshot } from '../api/legacy'
import { useEffect, useRef, useState } from 'react'
import { api, ApiError, type Snapshot } from '../api/client'

export function useLive(signedIn: boolean, onExpired: () => void) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [status, setStatus] = useState<'connecting' | 'live' | 'degraded'>('connecting')
  const [error, setError] = useState('')
  const [connection, setConnection] = useState(0)
  const expire = useRef(onExpired)
  expire.current = onExpired

  useEffect(() => {
    if (!signedIn) {
      setSnapshot(null)
      setStatus('connecting')
      setError('')
      return
    }
    const controller = new AbortController()
    let socket: WebSocket | undefined
    let retry: ReturnType<typeof setTimeout> | undefined
    let delay = 1000
    const apply = (value: Snapshot) => setSnapshot(previous =>
      !previous || Date.parse(value.generated_at) >= Date.parse(previous.generated_at) ? normalizeSnapshot(value) : previous)
    const connect = () => {
      if (controller.signal.aborted) return
      const endpoint = new URL('/api/v1/live', window.location.href)
      endpoint.protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      socket = new WebSocket(endpoint)
      socket.onmessage = event => {
        if (controller.signal.aborted) return
        const packet = JSON.parse(event.data) as {type: string; data: Snapshot; realtime: boolean}
        if (packet.type !== 'snapshot') return
        apply(packet.data)
        setStatus(packet.realtime ? 'live' : 'degraded')
        setError('')
      }
      socket.onopen = () => {
        delay = 1000
        setConnection(value => value + 1)
      }
      socket.onclose = () => {
        if (controller.signal.aborted) return
        setStatus('degraded')
        api('/auth/me', { signal: controller.signal }).catch(reason => {
          if (reason instanceof ApiError && reason.status === 401) expire.current()
        })
        retry = setTimeout(connect, delay)
        delay = Math.min(delay * 2, 15000)
      }
    }
    api<Snapshot>('/snapshot', { signal: controller.signal }).then(apply).catch(reason => {
      if (controller.signal.aborted) return
      if (reason instanceof ApiError && reason.status === 401) expire.current()
      else setError('暂时无法读取采集数据')
    })
    connect()
    return () => {
      controller.abort()
      clearTimeout(retry)
      socket?.close()
    }
  }, [signedIn])
  return { snapshot, status, error, connection }
}
