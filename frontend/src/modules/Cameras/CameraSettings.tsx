import { Plus, Minus, ChevronDown, ChevronRight } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../../api/client'
import { blank, message, safeManagementUrl, streamNames, useCameras, type Camera, type CameraFlags, type Draft, type Stream } from './cameraData'

function CameraChecks({value, canRecord, disabled, onChange}: {
  value: CameraFlags; canRecord: boolean; disabled?: boolean; onChange: (value: CameraFlags) => void
}) {
  return <>
    <label className="secondary camera-check camera-flag">
      <input type="checkbox" checked={value.enabled} disabled={disabled}
        onChange={event => onChange({
          enabled: event.target.checked,
          recording_enabled: event.target.checked && value.recording_enabled,
        })}/>激活
    </label>
    <label className="secondary camera-check camera-flag">
      <input type="checkbox" checked={value.recording_enabled} disabled={disabled || !value.enabled || !canRecord}
        onChange={event => onChange({enabled: value.enabled, recording_enabled: event.target.checked})}/>录像
    </label>
  </>
}
export function CameraSettings() {
  const { items, error, loading, load, updateFlags } = useCameras()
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

  function setStreamPath(channelId: string, streamId: Stream['id'], resource: string | null) {
    setDraft(current => ({...current, channels: current.channels.map(channel => channel.id !== channelId ? channel : {
      ...channel,
      streams: [...channel.streams.filter(stream => stream.id !== streamId),
        ...(resource === null ? [] : [{id: streamId, resource_path: resource}])],
    })}))
  }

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
      channels: c.channels?.map(ch => ({ ...ch, streams: ch.streams.map(st => ({ ...st })) }))
        ?? (c.access ? [{ id: '1', name: '通道 1', streams: [{ id: 'main', resource_path: c.access.resource ?? '' }] }] : []),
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
        password,
        management_url,
        ...fields
      } = draft
      if (management_url && !safeManagementUrl(management_url))
        throw new Error(
          '后台管理地址必须是有效的 HTTP 或 HTTPS URL，且不能包含凭据',
        )
      if (fields.channels.some(channel => !channel.streams.length))
        throw new Error('每个通道至少启用一路码流')
      const access = host.trim()
        ? {
            scheme,
            host: host.trim(),
            port: Number(port),
            username,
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
  async function saveFlags(camera: Camera, flags: CameraFlags) {
    if (busyRef.current) return
    busyRef.current = true
    setSaving(true)
    setFormError('')
    try {
      const {enabled, recording_enabled} = await api<Camera>(`/cameras/${camera.id}`, {
        method: 'PATCH', body: JSON.stringify(flags),
      })
      const confirmed = {enabled, recording_enabled}
      updateFlags(camera.id, confirmed)
      if (editing?.id === camera.id) setDraft(current => ({...current, ...confirmed}))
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
      <div className="camera-settings-heading">
        <h3>设备基本信息</h3>
        {!editing && <div className="camera-settings-controls">
          <CameraChecks value={draft} canRecord={!!cameraHost} disabled={saving}
            onChange={flags => setDraft(current => ({...current, ...flags}))}/>
        </div>}
      </div>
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
        {draft.channels.length > 0 && <section className="camera-config-channels" aria-label="通道配置">
          {draft.channels.map(channel => <div key={channel.id} className="camera-config-channel">
            <div className="camera-settings-heading">
              <strong>通道 {channel.id}</strong>
              <button type="button" className="secondary" onClick={() => setDraft(current => ({
                ...current, channels: current.channels.filter(item => item.id !== channel.id),
              }))}>删除通道</button>
            </div>
            <div className="camera-fields">
              <label>通道名称<input required maxLength={200} value={channel.name}
                onChange={event => setDraft({...draft, channels: draft.channels.map(item =>
                  item.id === channel.id ? {...item, name: event.target.value} : item)})}/></label>
              {(['main', 'sub'] as const).map(id => {
                const stream = channel.streams.find(item => item.id === id)
                const name = streamNames[id]
                return <div key={id} className="camera-stream-field">
                  <label className="camera-check"><input type="checkbox" checked={!!stream}
                    onChange={event => setStreamPath(channel.id, id, event.target.checked ? '' : null)}/>{name}</label>
                  <input aria-label={`通道 ${channel.id} ${name}路径`} placeholder="资源路径" disabled={!stream}
                    value={stream?.resource_path ?? ''} maxLength={4096}
                    onChange={event => setStreamPath(channel.id, id, event.target.value)}/>
                </div>
              })}
            </div>
          </div>)}
        </section>}
        <div className="camera-actions camera-form-actions">
          <button type="button" className="secondary" disabled={draft.channels.length >= 16}
            onClick={() => setDraft(current => {
              const id = Array.from({length: 16}, (_, index) => String(index + 1))
                .find(candidate => !current.channels.some(channel => channel.id === candidate))
              return id ? {...current, channels: [...current.channels, {id, name: `通道 ${id}`, streams: [{id: 'main', resource_path: ''}]}]} : current
            })}>添加通道</button>
          <button type="button" className="secondary" onClick={() => {
            setEditing(null)
            setExpanded(null)
            setDraft(blank())
            setFormError('')
          }}>取消编辑</button>
          <button type="submit" className="primary">
            {saving ? '保存中…' : '保存摄像头'}
          </button>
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
                      <strong>{c.name}</strong> · {c.source_configured ? '已配置源' : '未配置源'}
                      {c.probe_name ? ` · ${c.probe_name}` : ''}
                    </span>
                  </button>
                  <div className="camera-settings-controls">
                    <CameraChecks value={c} canRecord={c.source_configured} disabled={saving}
                      onChange={flags => void saveFlags(c, flags)}/>
                    {safeManagementUrl(c.management_url) && (
                      <a
                        className="secondary"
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
