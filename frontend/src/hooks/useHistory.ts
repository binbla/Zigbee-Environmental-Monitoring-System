import { normalizeHistory } from '../api/legacy'
import { useEffect, useRef, useState } from 'react'
import { api, type History } from '../api/client'

interface HistoryState { key: string; data: History | null; error: string }
export function useHistory(params: URLSearchParams, received: string | null, connection: number, enabled = true) {
  const key = params.toString()
  const rolling = !params.has('start')
  const [state, setState] = useState<HistoryState>({ key: '', data: null, error: '' })
  const head = useRef(received)
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    if (!enabled || !received || !rolling) return
    if (!head.current || Date.parse(received) - Date.parse(head.current) >= 12_000) {
      head.current = received
      setRevision(value => value + 1)
    }
  }, [enabled, key, received, rolling])

  useEffect(() => {
    if (!enabled || !rolling) return
    const timer = setInterval(() => setRevision(value => value + 1), 30_000)
    return () => clearInterval(timer)
  }, [enabled, rolling])

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    api<History>('/history?' + key, {signal: controller.signal}).then(data => {
      setState({key, data: normalizeHistory(data), error: ''})
    }).catch(reason => {
      if (!controller.signal.aborted) setState({key, data: null, error: reason.message})
    })
    return () => controller.abort()
  }, [key, connection, revision, enabled])

  return {
    data: state.key === key ? state.data : null,
    error: state.key === key ? state.error : '',
    loading: enabled && (state.key !== key || (!state.data && !state.error)),
    retry: () => setRevision(value => value + 1),
  }
}
