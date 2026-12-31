import { useEffect, useRef, useState } from 'react'
import { api } from '../../api/client'
import { message, safeManagementUrl, streamNames, useCameras, type Camera, type Channel, type Recording, type Stream } from './cameraData'

function viewerId() {
  const b = new Uint8Array(16)
  crypto.getRandomValues(b)
  b[6] = (b[6] & 15) | 64
  b[8] = (b[8] & 63) | 128
  const h = Array.from(b, x => x.toString(16).padStart(2, '0')).join('')
  return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`
}
function ChannelPlayer({ camera, channel }: { camera: Camera; channel: Channel }) {
  const video = useRef<HTMLVideoElement>(null)
  const cleanup = useRef<() => Promise<void>>(async () => {})
  const queue = useRef(Promise.resolve())
  const generation = useRef(0)
  const [active, setActive] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [stream, setStream] = useState<Stream['id']>(channel.streams.some(s => s.id === 'sub') ? 'sub' : 'main')
  function stop() {
    generation.current++
    const old = cleanup.current
    cleanup.current = async () => {}
    queue.current = queue.current.then(old)
    setActive(false); setBusy(false); setPlaying(false)
  }
  useEffect(() => () => { generation.current++; const old = cleanup.current; queue.current = queue.current.then(old) }, [])
  function play(selected = stream) {
    const n = ++generation.current
    const old = cleanup.current
    cleanup.current = async () => {}
    setActive(true); setBusy(true); setPlaying(false); setError(''); setStream(selected)
    queue.current = queue.current.then(old).then(async () => {
      if (n !== generation.current) return
      const id = viewerId()
      const path = `/cameras/${camera.id}/channels/${encodeURIComponent(channel.id)}/streams/${selected}/live?viewer_id=${id}`
      let hls: { destroy: () => void } | undefined
      let released = false
      const release = async () => {
        if (released) return
        released = true
        hls?.destroy()
        const v = video.current
        if (v) { v.pause(); v.removeAttribute('src'); v.load() }
        try { await api(path, { method: 'DELETE', signal: AbortSignal.timeout(8000), keepalive: true }) } catch { /* The lease also expires on the server. */ }
      }
      cleanup.current = release
      try {
        let url = ''
        const deadline = Date.now() + 30000
        while (n === generation.current && Date.now() < deadline) {
          const result = await api<{ ready: boolean; url: string }>(path, { method: 'POST', signal: AbortSignal.timeout(8000) })
          if (n !== generation.current) break
          if (result.ready) { url = result.url; break }
          await new Promise(resolve => setTimeout(resolve, 1000))
        }
        if (n !== generation.current) { await release(); return }
        if (!url) throw new Error('直播启动超时，请重试')
        const parsed = new URL(url, location.href)
        if (parsed.origin !== location.origin) throw new Error('直播地址必须为同源地址')
        const v = video.current
        if (!v) { await release(); return }
        const Hls = (await import('hls.js')).default
        if (n !== generation.current) { await release(); return }
        if (Hls.isSupported()) {
          const instance = new Hls(); hls = instance
          instance.on(Hls.Events.MANIFEST_PARSED, () => { void v.play().catch(() => {}) })
          instance.on(Hls.Events.ERROR, (_event, data) => { if (data.fatal && n === generation.current) { setError('直播播放中断，请重试。'); stop() } })
          instance.loadSource(parsed.href); instance.attachMedia(v)
        } else if (v.canPlayType('application/vnd.apple.mpegurl')) { v.src = parsed.href; void v.play().catch(() => {}) }
        else throw new Error('浏览器不支持 HLS 播放')
        setBusy(false)
      } catch (e) {
        await release()
        if (n === generation.current) { setError(message(e)); setActive(false); setBusy(false) }
      }
    })
  }
  return <div className="camera-channel">
    <div className="camera-title"><strong>{channel.name}</strong><span>{!camera.enabled ? '已停用' : error ? '播放失败' : playing ? '播放中' : active ? '连接中' : '待播放'}</span></div>
    <video ref={video} controls muted autoPlay playsInline hidden={!active} aria-label={`${camera.name} ${channel.name}直播`} onPlaying={() => setPlaying(true)} onError={() => { if (active && !busy) { setError('直播播放中断，请重试。'); stop() } }} />
    <div className="camera-actions">
      {channel.streams.length > 1
        ? <select aria-label={`${channel.name}码流`} value={stream} onChange={event => {
          const next = event.target.value as Stream['id']
          if (active) play(next)
          else setStream(next)
        }}>{channel.streams.map(item => <option key={item.id} value={item.id}>{streamNames[item.id]}</option>)}</select>
        : <span className="camera-stream-label">{channel.streams[0] && streamNames[channel.streams[0].id]}</span>}
      {active ? <button className="secondary" onClick={stop}>停止播放</button>
        : <button className="secondary" disabled={!camera.enabled || !camera.source_configured || !channel.streams.length} onClick={() => play()}>播放直播</button>}
    </div>
    {busy && <p role="status">正在启动直播…</p>}{error && <p role="alert" className="form-error">{error}</p>}</div>
}
function Player({ camera }: { camera: Camera }) {
  const [recordings, setRecordings] = useState<Recording[] | null>(null)
  const [error, setError] = useState('')
  const channels = camera.channels ?? (camera.source_configured ? [{ id: '1', name: '通道 1', streams: [{ id: 'main' as const }] }] : [])
  async function showRecordings() { try { setError(''); const r = await api<{ items: Recording[] }>(`/cameras/${camera.id}/recordings`); setRecordings(r.items) } catch (e) { setError(message(e)) } }
  return <article className="camera-card"><div className="camera-title"><strong>{camera.name}</strong><span>{camera.enabled ? '已启用' : '已停用'}{camera.recording_enabled ? ' · 录像已开启' : ''}</span></div>
    <p>{[camera.probe_name, camera.location, camera.description].filter(Boolean).join(' · ') || '未填写位置'}</p>
    {channels.length > 0 && <div className="camera-channels">{channels.map(ch => <ChannelPlayer key={ch.id} camera={camera} channel={ch} />)}</div>}
    {!channels.length && <p>未配置播放通道。</p>}
    {safeManagementUrl(camera.management_url) && <p><a href={safeManagementUrl(camera.management_url)} target="_blank" rel="noopener noreferrer">后台管理</a></p>}
    <button className="secondary" onClick={showRecordings}>查看录像</button>{error && <p role="alert">{error}</p>}
    {recordings && (recordings.length ? <ul>{recordings.map(r => <li key={r.name}><a href={r.url}>{r.name}</a> · {(r.size / 1048576).toFixed(1)} MB {r.created_at && `· ${new Date(r.created_at).toLocaleString()}`}</li>)}</ul> : <p>暂无已完成录像</p>)}
  </article>
}
export function CameraDashboard() {
  const { items, error, loading, load } = useCameras()
  return (
    <section className="panel camera-panel">
      <div className="panel-heading">
        <div className="panel-title">
          <div>
            <h2>摄像头</h2>
            <p>按需播放，不自动连接</p>
          </div>
        </div>
      </div>
      {loading ? (
        <p>正在读取摄像头…</p>
      ) : error ? (
        <p role="alert">
          {error}{' '}
          <button className="secondary" onClick={() => void load()}>
            重试
          </button>
        </p>
      ) : items.length ? (
        <div className="camera-grid">
          {items.map((c) => (
            <Player key={c.id} camera={c} />
          ))}
        </div>
      ) : (
        <p>暂无摄像头，请联系管理员配置。</p>
      )}
    </section>
  )
}
