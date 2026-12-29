import { Plus, Minus, ChevronDown, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../../api/client'
import './cameras.css'

type Camera = {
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
    resource: string
    has_password: boolean
  } | null
  management_url: string | null
  management_url_override: string | null
}
type Draft = {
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
  resource: string
  password: string
  management_url: string
}
type Recording = {
  name: string
  url: string
  size: number
  created_at?: string
}
const blank = (): Draft => ({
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
  resource: '',
  password: '',
  management_url: '',
})
const message = (e: unknown) => (e instanceof Error ? e.message : '请求失败')
function safeManagementUrl(value: string | null): string | undefined {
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
function useCameras() {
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
  return { items, error, loading, load }
}
function Player({ camera }: { camera: Camera }) {
  const video = useRef<HTMLVideoElement>(null),
    stopRef = useRef<() => void>(() => {})
  const [active, setActive] = useState(false),
    [error, setError] = useState(''),
    [busy, setBusy] = useState(false)
  const [recordings, setRecordings] = useState<Recording[] | null>(null),
    [recError, setRecError] = useState('')
  useEffect(() => () => stopRef.current(), [])
  async function play() {
    stopRef.current()
    const controller = new AbortController()
    let hls: { destroy: () => void } | undefined
    stopRef.current = () => {
      controller.abort()
      hls?.destroy()
      const v = video.current
      if (v) {
        v.pause()
        v.removeAttribute('src')
        v.load()
      }
    }
    setActive(true)
    setBusy(true)
    setError('')
    let timedOut = false
    const timeout = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, 30000)
    try {
      let url = ''
      const deadline = Date.now() + 30000
      while (Date.now() < deadline) {
        const result = await api<{ ready: boolean; url: string }>(
          `/cameras/${camera.id}/live`,
          { method: 'POST', signal: controller.signal },
        )
        if (result.ready) {
          url = result.url
          break
        }
        await new Promise<void>((resolve, reject) => {
          const timer = setTimeout(resolve, 1000)
          controller.signal.addEventListener(
            'abort',
            () => {
              clearTimeout(timer)
              reject(new DOMException('Aborted', 'AbortError'))
            },
            { once: true },
          )
        })
      }
      if (!url) throw new Error('直播启动超时，请重试')
      const parsed = new URL(url, location.href)
      if (parsed.origin !== location.origin)
        throw new Error('直播地址必须为同源地址')
      const v = video.current
      if (!v || controller.signal.aborted) return
      const Hls = (await import('hls.js')).default
      if (controller.signal.aborted) return
      if (Hls.isSupported()) {
        const instance = new Hls()
        hls = instance
        instance.on(Hls.Events.MANIFEST_PARSED, () => {
          void v.play().catch(() => {})
        })
        instance.on(Hls.Events.ERROR, (_event, data) => {
          if (data.fatal && !controller.signal.aborted) {
            setError('直播播放中断，请重试。')
            stop()
          }
        })
        instance.loadSource(parsed.href)
        instance.attachMedia(v)
      } else if (v.canPlayType('application/vnd.apple.mpegurl')) {
        v.src = parsed.href
        void v.play().catch(() => {})
      } else {
        throw new Error('浏览器不支持 HLS 播放')
      }
    } catch (e) {
      if (!controller.signal.aborted || timedOut) {
        setError(timedOut ? '直播启动超时，请重试' : message(e))
        stop()
      }
    } finally {
      clearTimeout(timeout)
      if (!controller.signal.aborted || timedOut) setBusy(false)
    }
  }
  function stop() {
    stopRef.current()
    setActive(false)
    setBusy(false)
  }
  async function showRecordings() {
    try {
      setRecError('')
      const result = await api<{ items: Recording[] }>(
        `/cameras/${camera.id}/recordings`,
      )
      setRecordings(result.items)
    } catch (e) {
      setRecError(message(e))
    }
  }
  return (
    <article className="camera-card">
      <div className="camera-title">
        <strong>{camera.name}</strong>
        <span>
          {camera.enabled ? '已启用' : '已停用'}
          {camera.recording_enabled ? ' · 录像已开启' : ''}
        </span>
      </div>
      <p>
        {[camera.probe_name, camera.location, camera.description]
          .filter(Boolean)
          .join(' · ') || '未填写位置'}
      </p>
      <video
        ref={video}
        controls
        muted
        autoPlay
        playsInline
        hidden={!active}
        onError={() => {
          if (active && !busy) {
            setError('直播播放中断，请重试。')
            stop()
          }
        }}
        aria-label={`${camera.name}直播`}
      />
      {safeManagementUrl(camera.management_url) && (
        <p>
          <a
            href={safeManagementUrl(camera.management_url)}
            target="_blank"
            rel="noopener noreferrer"
          >
            后台管理
          </a>
        </p>
      )}
      <div className="camera-actions">
        {active ? (
          <button className="secondary" onClick={stop}>
            停止播放
          </button>
        ) : (
          <button
            className="secondary"
            disabled={!camera.enabled || !camera.source_configured}
            onClick={play}
          >
            播放直播
          </button>
        )}
        <button className="secondary" onClick={showRecordings}>
          查看录像
        </button>
      </div>
      {busy && <p role="status">正在启动直播…</p>}
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      {recError && (
        <p role="alert" className="form-error">
          {recError}
        </p>
      )}
      {recordings &&
        (recordings.length ? (
          <ul>
            {recordings.map((r) => (
              <li key={r.name}>
                <a href={r.url}>{r.name}</a> · {(r.size / 1048576).toFixed(1)}{' '}
                MB{' '}
                {r.created_at && `· ${new Date(r.created_at).toLocaleString()}`}
              </li>
            ))}
          </ul>
        ) : (
          <p>暂无已完成录像</p>
        ))}
    </article>
  )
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
export function CameraSettings() {
  const { items, error, loading, load } = useCameras()
  const [probes, setProbes] = useState<{ id: string; name: string }[]>([]),
    [probeError, setProbeError] = useState('')
  const [draft, setDraft] = useState<Draft>(blank),
    [editing, setEditing] = useState<Camera | null>(null),
    [saving, setSaving] = useState(false),
    [formError, setFormError] = useState('')
  const [expanded, setExpanded] = useState<number | 'new' | null>(null)
  const busyRef = useRef(false)
  useEffect(() => {
    const c = new AbortController()
    api<{ layout: { probes: { id: string; name: string }[] } }>('/room', {
      signal: c.signal,
    })
      .then((r) => setProbes(r.layout.probes))
      .catch((e) => {
        if (!c.signal.aborted) setProbeError(message(e))
      })
    return () => c.abort()
  }, [])
  const cameraHost = draft.host.trim()
  const managementPlaceholder = cameraHost
    ? `http://${cameraHost.includes(':') ? '[' + cameraHost + ']' : cameraHost}:80`
    : '留空使用默认地址'

  function edit(c: Camera) {
    setEditing(c)
    setDraft({
      name: c.name,
      description: c.description,
      manufacturer: c.manufacturer,
      model: c.model,
      probe_id: c.probe_id,
      enabled: c.enabled,
      recording_enabled: c.recording_enabled,
      scheme: c.access?.scheme ?? 'rtsp',
      host: c.access?.host ?? '',
      port: String(c.access?.port ?? 554),
      username: c.access?.username ?? '',
      resource: c.access?.resource ?? '',
      password: '',
      management_url: c.management_url_override ?? '',
    })
    setFormError('')
  }
  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busyRef.current) return
    busyRef.current = true
    setSaving(true)
    setFormError('')
    try {
      const {
        scheme,
        host,
        port,
        username,
        resource,
        password,
        management_url,
        ...fields
      } = draft
      if (management_url && !safeManagementUrl(management_url))
        throw new Error(
          '后台管理地址必须是有效的 HTTP 或 HTTPS URL，且不能包含凭据',
        )
      const access = host.trim()
        ? {
            scheme,
            host: host.trim(),
            port: Number(port),
            username,
            resource,
            ...(password ? { password } : {}),
          }
        : null
      const body = { ...fields, access, management_url: management_url || null }
      const saved = await api<Camera>(
        editing ? `/cameras/${editing.id}` : '/cameras',
        {
          method: editing ? 'PATCH' : 'POST',
          body: JSON.stringify(body),
        },
      )
      edit(saved)
      setExpanded(saved.id)
      await load()
    } catch (e) {
      setFormError(message(e))
    } finally {
      busyRef.current = false
      setSaving(false)
    }
  }
  async function remove(c: Camera) {
    if (busyRef.current || !window.confirm(`删除摄像头“${c.name}”？`)) return
    busyRef.current = true
    setSaving(true)
    setFormError('')
    try {
      await api(`/cameras/${c.id}`, { method: 'DELETE' })
      if (editing?.id === c.id) {
        setEditing(null)
        setDraft(blank())
        setExpanded(null)
      }
      await load()
    } catch (e) {
      setFormError(message(e))
    } finally {
      busyRef.current = false
      setSaving(false)
    }
  }
  const form = (
    <form onSubmit={submit}>
      <h3>{editing ? '编辑摄像头' : '添加摄像头'}</h3>
      <fieldset disabled={saving}>
        <div className="camera-fields">
          {(['name', 'description', 'manufacturer', 'model'] as const).map(
            (key, i) => (
              <label key={key}>
                {['名称', '描述', '厂商', '型号'][i]}
                <input
                  required={key === 'name'}
                  maxLength={key === 'description' ? 2000 : 200}
                  value={draft[key]}
                  onChange={(e) =>
                    setDraft({ ...draft, [key]: e.target.value })
                  }
                />
              </label>
            ),
          )}
          <label>
            协议
            <select
              value={draft.scheme}
              onChange={(e) => {
                const scheme = e.target.value as 'rtsp' | 'rtsps'
                setDraft({
                  ...draft,
                  scheme,
                  port: scheme === 'rtsp' ? '554' : '322',
                })
              }}
            >
              <option value="rtsp">RTSP</option>
              <option value="rtsps">RTSPS</option>
            </select>
          </label>
          <label>
            地址（主机）
            <input
              value={draft.host}
              onChange={(e) => setDraft({ ...draft, host: e.target.value })}
              placeholder="留空表示无视频流"
            />
          </label>
          <label>
            端口
            <input
              type="number"
              min="1"
              max="65535"
              required={!!draft.host.trim()}
              value={draft.port}
              onChange={(e) => setDraft({ ...draft, port: e.target.value })}
            />
          </label>
          <label>
            用户
            <input
              autoComplete="off"
              value={draft.username}
              onChange={(e) => setDraft({ ...draft, username: e.target.value })}
            />
          </label>
          <label>
            密码
            <input
              type="password"
              autoComplete="new-password"
              value={draft.password}
              onChange={(e) => setDraft({ ...draft, password: e.target.value })}
              placeholder={
                editing?.access?.has_password
                  ? '已配置，留空保留'
                  : '未配置，可选'
              }
            />
          </label>
          <label>
            资源路径
            <input
              value={draft.resource}
              onChange={(e) => setDraft({ ...draft, resource: e.target.value })}
            />
          </label>
          <label>
            后台管理地址
            <input
              type="url"
              value={draft.management_url}
              onChange={(e) =>
                setDraft({ ...draft, management_url: e.target.value })
              }
              placeholder={managementPlaceholder}
            />
          </label>
          <label>
            布局绑定位置
            <select
              value={draft.probe_id || ''}
              onChange={(e) =>
                setDraft({ ...draft, probe_id: e.target.value || null })
              }
            >
              <option value="">不关联</option>
              {draft.probe_id &&
                !probes.some((p) => p.id === draft.probe_id) && (
                  <option value={draft.probe_id}>{draft.probe_id}</option>
                )}
              {probes.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            {probeError && (
              <small role="alert">读取布点失败：{probeError}</small>
            )}
          </label>
        </div>
        <label className="camera-check">
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(e) =>
              setDraft({
                ...draft,
                enabled: e.target.checked,
                recording_enabled: e.target.checked && draft.recording_enabled,
              })
            }
          />
          启用摄像头
        </label>
        <label className="camera-check">
          <input
            type="checkbox"
            disabled={!draft.enabled}
            checked={draft.recording_enabled}
            onChange={(e) =>
              setDraft({ ...draft, recording_enabled: e.target.checked })
            }
          />
          启用录像
        </label>
        <div className="camera-actions">
          <button className="primary">
            {saving ? '保存中…' : '保存摄像头'}
          </button>
          {editing && (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setEditing(null)
                setExpanded(null)
                setDraft(blank())
                setFormError('')
              }}
            >
              取消编辑
            </button>
          )}
        </div>
      </fieldset>
    </form>
  )
  return (
    <section className="settings camera-settings">
      <div className="panel">
        <div className="camera-settings-heading">
          <h2>摄像头管理</h2>
          <button
            type="button"
            className="secondary camera-icon"
            aria-label="新增摄像头"
            aria-expanded={expanded === 'new'}
            disabled={saving}
            onClick={() => {
              if (expanded === 'new') {
                setExpanded(null)
                return
              }
              setEditing(null)
              setDraft(blank())
              setFormError('')
              setExpanded('new')
            }}
          >
            <Plus size={18} />
          </button>
        </div>
        {formError && (
          <p role="alert" className="form-error">
            {formError}
          </p>
        )}
        {expanded === 'new' && form}
        {loading ? (
          <p>正在读取摄像头…</p>
        ) : error ? (
          <p role="alert">
            {error}{' '}
            <button
              type="button"
              className="secondary"
              onClick={() => void load()}
            >
              重试
            </button>
          </p>
        ) : items.length ? (
          <div className="camera-list">
            {items.map((c) => (
              <div className="camera-settings-card" key={c.id}>
                <div className="camera-settings-row">
                  <button
                    type="button"
                    className="camera-expand"
                    aria-expanded={expanded === c.id}
                    disabled={saving}
                    onClick={() => {
                      if (expanded === c.id) {
                        setExpanded(null)
                        return
                      }
                      edit(c)
                      setExpanded(c.id)
                    }}
                  >
                    {expanded === c.id ? (
                      <ChevronDown size={18} />
                    ) : (
                      <ChevronRight size={18} />
                    )}
                    <span>
                      <strong>{c.name}</strong> · {c.enabled ? '启用' : '停用'}{' '}
                      · {c.source_configured ? '已配置源' : '未配置源'} ·{' '}
                      {c.recording_enabled ? '录像已开启' : '录像关闭'}
                      {c.probe_name ? ` · ${c.probe_name}` : ''}
                    </span>
                  </button>
                  {safeManagementUrl(c.management_url) && (
                    <a
                      href={safeManagementUrl(c.management_url)}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      后台管理
                    </a>
                  )}
                  <button
                    type="button"
                    className="secondary camera-icon"
                    aria-label={`删除${c.name}`}
                    disabled={saving}
                    onClick={() => void remove(c)}
                  >
                    <Minus size={18} />
                  </button>
                </div>
                {expanded === c.id && form}
              </div>
            ))}
          </div>
        ) : (
          <p>暂无摄像头。</p>
        )}
      </div>
    </section>
  )
}
