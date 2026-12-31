import { useEffect, useState } from 'react'
import { api } from '../../api/client'

export type Stream = { id: 'main' | 'sub'; resource_path?: string }
export const streamNames: Record<Stream['id'], string> = {main: '主码流', sub: '子码流'}
export type Channel = { id: string; name: string; streams: Stream[] }
export type Camera = {
  channels?: Channel[]
  id: number
  name: string
  description: string
  location: string
  manufacturer: string
  model: string
  probe_id: string | null
  probe_name?: string | null
  enabled: boolean
  recording_enabled: boolean
  source_configured: boolean
  access: {
    scheme: 'rtsp' | 'rtsps'
    host: string
    port: number
    username: string
    resource?: string
    has_password: boolean
  } | null
  management_url: string | null
  management_url_override: string | null
}
export type Draft = {
  name: string
  description: string
  manufacturer: string
  model: string
  probe_id: string | null
  enabled: boolean
  recording_enabled: boolean
  scheme: 'rtsp' | 'rtsps'
  host: string
  port: string
  username: string
  channels: Channel[]
  password: string
  management_url: string
}
export type Recording = {
  name: string
  url: string
  size: number
  created_at?: string
}
export const blank = (): Draft => ({
  name: '',
  description: '',
  manufacturer: '',
  model: '',
  probe_id: null,
  enabled: true,
  recording_enabled: false,
  scheme: 'rtsp',
  host: '',
  port: '554',
  username: '',
  channels: [],
  password: '',
  management_url: '',
})
export const message = (e: unknown) => (e instanceof Error ? e.message : '请求失败')
export function safeManagementUrl(value: string | null): string | undefined {
  if (!value) return undefined
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) &&
      !url.username &&
      !url.password
      ? value
      : undefined
  } catch {
    return undefined
  }
}
export function useCameras() {
  const [items, setItems] = useState<Camera[]>([]),
    [error, setError] = useState(''),
    [loading, setLoading] = useState(true)
  async function load(signal?: AbortSignal) {
    try {
      const data = await api<Camera[]>('/cameras', { signal })
      if (!signal?.aborted) {
        setItems(data)
        setError('')
      }
    } catch (e) {
      if (!signal?.aborted) setError(message(e))
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }
  useEffect(() => {
    const c = new AbortController()
    void load(c.signal)
    return () => c.abort()
  }, [])
  function updateFlags(id: number, flags: CameraFlags) {
    setItems(current => current.map(camera => camera.id === id ? {...camera, ...flags} : camera))
  }
  return { items, error, loading, load, updateFlags }
}

export type CameraFlags = Pick<Camera, 'enabled' | 'recording_enabled'>

