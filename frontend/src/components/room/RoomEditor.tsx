import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Download, Plus, Save, Trash2, Upload, X } from 'lucide-react'
import { api } from '../../api/client'
import { layoutSource, parseLayoutSource } from './layoutSource'
import DraftMap from './DraftMap'
import { kindNames, renderedItem, type ItemKind, type Position, type RoomItem, type Rotation } from '../../spatial'
import type { Layout, Reading, SavedRoom } from './model'

type Tab = 'room' | 'objects' | 'probes' | 'json'
const tabs: {key: Tab; title: string}[] = [
  {key: 'room', title: '房间'}, {key: 'objects', title: '物件'},
  {key: 'probes', title: '监测点'}, {key: 'json', title: 'JSONC'},
]
const axes = [{key: 'x', title: 'X · 左右'}, {key: 'y', title: 'Y · 纵深'}, {key: 'z', title: 'Z · 高度'}] as const
const fanSizes = [{key: 'width', title: '直径'}, {key: 'depth', title: '厚度'}] as const
const sizes = [{key: 'width', title: '宽度'}, {key: 'depth', title: '深度'}, {key: 'height', title: '高度'}] as const

// LAN HTTP origins support getRandomValues but may lack randomUUID.
function layoutId(kind: 'object' | 'probe') {
  const bytes = crypto.getRandomValues(new Uint8Array(8))
  return kind + '-' + Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
}

function Numeric({label, value, change}: {label: string; value: number; change: (value: number) => void}) {
  return <label>{label}（米）<input type="number" step="any" min={0} required value={value}
    onChange={event => change(Number(event.target.value))}/></label>
}

function Positions({item, change}: {item: Position; change: (partial: Partial<Position>) => void}) {
  return <div className="room-input-grid">{axes.map(({key, title}) =>
    <Numeric key={key} label={title} value={item[key]} change={value => change({[key]: value})}/>)}</div>
}

export default function RoomEditor({record, readings, close, saved, probeLimit}: {
  probeLimit: number
  record: SavedRoom; readings: Map<number, Reading>; close: () => void; saved: (value: SavedRoom) => void
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [layout, setLayout] = useState<Layout>(() => structuredClone(record.layout))
  const [tab, setTab] = useState<Tab>('probes')
  const [objectId, setObjectId] = useState(layout.objects[0]?.id || '')
  const [probeId, setProbeId] = useState(layout.probes[0]?.id || '')
  const [raw, setRaw] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const object = layout.objects.find(item => item.id === objectId)
  const probe = layout.probes.find(item => item.id === probeId)

  useEffect(() => {
    const element = dialog.current
    if (element && !element.open) element.showModal()
  }, [])

  function selectTab(key: Tab) {
    if (key === tab) return
    if (tab === 'json' && raw !== layoutSource(record, layout)
      && !window.confirm('离开会放弃未保存的 JSONC 修改。确定离开？')) return
    if (key === 'json') setRaw(layoutSource(record, layout))
    setError('')
    setTab(key)
  }

  const [newKind, setNewKind] = useState<ItemKind>('rack')

  function addObject() {
    const id = layoutId('object')
    const sizes = {
      rack: [.8, .95, 1.9], switch: [.8, .95, 1.9], door: [1, .1, 2.1], ac: [.9, .35, .45],
      desk: [1.4, .7, .75], chair: [.55, .55, .9], kvm_cart: [.6, .55, 1.55], fan: [.55, .12, .55],
    }
    const [width, depth, height] = sizes[newKind]
    const item: RoomItem = {
      id, kind: newKind, name: kindNames[newKind], x: layout.room.width/2, y: layout.room.depth/2, z: 0,
      width: Math.min(width, layout.room.width), depth: Math.min(depth, layout.room.depth),
      height: Math.min(height, layout.room.height), rotation: 0,
    }
    setLayout(value => ({...value, objects: [...value.objects, item]}))
    setObjectId(id)
  }

  function addProbe() {
    const id = layoutId('probe')
    setLayout(value => ({...value, probes: [...value.probes, {id, name: '新布点', channel_id: null,
      x: value.room.width/2, y: value.room.depth/2, z: Math.min(1.8, value.room.height)}]}))
    setProbeId(id)
  }

  function download() {
    const objectUrl = URL.createObjectURL(new Blob([raw], {type: 'application/jsonc'}))
    const link = document.createElement('a')
    link.href = objectUrl
    link.download = 'zems-room.jsonc'
    link.click()
    setTimeout(() => URL.revokeObjectURL(objectUrl), 1000)
  }

  async function save(event: FormEvent) {
    event.preventDefault()
    setSaving(true)
    setError('')
    try {
      const source = tab === 'json' ? raw : layoutSource(record, layout)
      if (new Blob([source]).size > 200_000) throw new Error('布局文件不能超过 200 KB')
      const document = tab === 'json' ? parseLayoutSource(source) : layout
      const legacy = document && typeof document === 'object' && 'version' in document && document.version === 1
      if (document && typeof document === 'object' && 'probes' in document
          && Array.isArray(document.probes) && document.probes.length > probeLimit) {
        throw new Error(`布局中有 ${document.probes.length} 个布点，最多支持 ${probeLimit} 个。请检查 JSONC 的 probes 数组。`)
      }
      const result = await api<SavedRoom>('/room', {
        method: 'PUT', body: JSON.stringify({revision: record.revision, layout: document, source: legacy ? undefined : source}),
      })
      saved(result)
    } catch (reason) { setError(reason instanceof Error ? reason.message : '保存失败') }
    finally { setSaving(false) }
  }

  return <dialog ref={dialog} className="edit-dialog room-editor"
    onCancel={event => {event.preventDefault(); if (!saving) close()}}>
    <form onSubmit={save}>
      <div className="dialog-heading"><div><h2>编辑空间布局</h2><p>坐标原点为门侧左下角，Z 为离地高度</p></div>
        <button type="button" className="icon-btn" aria-label="关闭布局编辑" disabled={saving} onClick={close}><X size={18}/></button>
      </div>
      <div className="segmented room-editor-tabs">{tabs.map(item => <button key={item.key}
        type="button" className={tab === item.key ? 'selected' : ''} aria-pressed={tab === item.key}
        onClick={() => selectTab(item.key)}>{item.title}</button>)}</div>

      {tab === 'room' && <div className="room-editor-fields">
        <label>房间名称<input required maxLength={50} value={layout.room.name} onChange={event =>
          setLayout(value => ({...value, room: {...value.room, name: event.target.value}}))}/></label>
        <div className="room-input-grid">{sizes.map(({key, title}) => <Numeric key={key} label={title} value={layout.room[key]}
          change={number => setLayout(value => ({...value, room: {...value.room, [key]: number}}))}/>)}</div>
      </div>}

      {tab === 'objects' && <div className="room-editor-fields">
        <div className="room-edit-select"><label>物件<select value={objectId} onChange={event => setObjectId(event.target.value)}>
          {layout.objects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label><label>新增类型<select value={newKind} onChange={event => setNewKind(event.target.value as ItemKind)}>
          {Object.entries(kindNames).map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}
        </select></label><button type="button" className="secondary" onClick={addObject}><Plus size={14}/> 新增</button></div>
        <DraftMap layout={layout} scope="objects" selected={objectId} select={setObjectId} move={(id, x, y) =>
          setLayout(value => ({...value, objects: value.objects.map(item => item.id === id ? {...item, x, y} : item)}))}/>
        {object && <>
          <div className="room-input-grid"><label>名称<input required maxLength={50} value={object.name} onChange={event =>
            setLayout(value => ({...value, objects: value.objects.map(item => item.id === objectId ? {...item, name: event.target.value} : item)}))}/></label>
            <label>类型<select value={object.kind} onChange={event => setLayout(value => ({...value, objects: value.objects.map(item =>
              item.id === objectId ? renderedItem({...item, kind: event.target.value as ItemKind}) : item)}))}>
              {Object.entries(kindNames).map(([kind, name]) => <option key={kind} value={kind}>{name}</option>)}</select></label>
            <label>旋转<select value={object.rotation} onChange={event => setLayout(value => ({...value, objects: value.objects.map(item =>
              item.id === objectId ? {...item, rotation: Number(event.target.value) as Rotation} : item)}))}>
              {[0, 90, 180, 270].map(angle => <option key={angle} value={angle}>{angle}°</option>)}</select></label>
          </div>
          <Positions item={object} change={partial => setLayout(value => ({...value, objects: value.objects.map(item =>
            item.id === objectId ? {...item, ...partial} : item)}))}/>
          <div className="room-input-grid">{(object.kind === 'fan' ? fanSizes : sizes).map(({key, title}) => <Numeric key={key} label={title} value={renderedItem(object)[key]}
            change={number => setLayout(value => ({...value, objects: value.objects.map(item =>
              item.id !== objectId ? item : item.kind === 'fan' && key === 'width'
                ? {...item, width: number, height: number} : {...item, [key]: number})}))}/>)}</div>
          <button type="button" className="secondary room-remove" onClick={() => {
            const remaining = layout.objects.filter(item => item.id !== objectId)
            setLayout({...layout, objects: remaining}); setObjectId(remaining[0]?.id || '')
          }}><Trash2 size={14}/> 从布局移除</button>
        </>}
      </div>}

      {tab === 'probes' && <div className="room-editor-fields">
        <div className="room-edit-select"><label>监测点位置（{layout.probes.length} / {probeLimit}）<select value={probeId} onChange={event => setProbeId(event.target.value)}>
          {layout.probes.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label><button type="button" className="secondary" disabled={layout.probes.length >= probeLimit} onClick={addProbe}><Plus size={14}/> 新增</button></div>
        <DraftMap layout={layout} scope="probes" selected={probeId} select={setProbeId} move={(id, x, y) =>
          setLayout(value => ({...value, probes: value.probes.map(item => item.id === id ? {...item, x, y} : item)}))}/>
        {probe && <>
          <label>位置标签（监测点未命名时显示）<input required maxLength={50} value={probe.name} onChange={event =>
            setLayout(value => ({...value, probes: value.probes.map(item => item.id === probeId ? {...item, name: event.target.value} : item)}))}/></label>
          <label>绑定监测点<select value={probe.channel_id ?? ''} onChange={event => setLayout(value => ({...value, probes: value.probes.map(item =>
            item.id === probeId ? {...item, channel_id: event.target.value ? Number(event.target.value) : null} : item)}))}>
            <option value="">未绑定</option>
            {[...readings.values()].filter(item => !layout.probes.some(other => other.id !== probe.id && other.channel_id === item.channelId)).map(item =>
              <option key={item.channelId} value={item.channelId}>{[item.device, item.title, item.reference].filter(Boolean).join(' / ')}</option>)}
          </select></label>
          <Positions item={probe} change={partial => setLayout(value => ({...value, probes: value.probes.map(item =>
            item.id === probeId ? {...item, ...partial} : item)}))}/>
          <button type="button" className="secondary room-remove" onClick={() => {
            const remaining = layout.probes.filter(item => item.id !== probeId)
            setLayout({...layout, probes: remaining}); setProbeId(remaining[0]?.id || '')
          }}><Trash2 size={14}/> 从布局移除</button>
        </>}
      </div>}

      {tab === 'json' && <div className="room-editor-fields">
        <div className="room-json-actions"><button type="button" className="secondary" onClick={download}><Download size={15}/> 导出 JSONC</button>
          <label className="secondary room-file"><Upload size={15}/> 导入 JSONC<input type="file" accept=".jsonc,.json,application/jsonc,application/json" onChange={async event => {
            const file = event.target.files?.[0]
            if (!file) return
            if (file.size > 200_000) {setError('布局文件不能超过 200 KB'); return}
            try { setRaw(await file.text()); setError('') }
            catch {setError('无法读取布局文件')}
          }}/></label>
        </div>
        <label>JSONC 布局（支持 //、/* … */ 注释和尾逗号）<textarea className="room-json" spellCheck={false} rows={13} required value={raw}
          onChange={event => setRaw(event.target.value)}/></label>
      </div>}
      {error && <p role="alert" className="form-error">{error}</p>}
      <div className="room-editor-actions"><button type="button" className="secondary" disabled={saving} onClick={close}>取消</button>
        <button className="primary" disabled={saving}><Save size={15}/>{saving ? '保存中…' : '保存布局'}</button></div>
    </form>
  </dialog>
}
