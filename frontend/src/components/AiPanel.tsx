import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react'
import { Bot, Send, Trash2, X } from 'lucide-react'
import { api, ApiError } from '../api/client'
import './ai-panel.css'

const AssistantMarkdown = lazy(() => import('./AssistantMarkdown'))

type Message = {role: 'user' | 'assistant'; content: string}

export default function AiPanel({open, close, statusRevision}: {open: boolean; close: () => void; statusRevision: number}) {
  const [status, setStatus] = useState<{enabled: boolean; model: string | null} | null>(null)
  const [statusError, setStatusError] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    const controller = new AbortController()
    api<{enabled: boolean; model: string | null}>('/ai/status', {signal: controller.signal}).then(value => {
      if (controller.signal.aborted) return
      setStatus(value)
      setStatusError(false)
    }).catch(() => { if (!controller.signal.aborted) setStatusError(true) })
    return () => controller.abort()
  }, [statusRevision])
  useEffect(() => { end.current?.scrollIntoView({block: 'nearest'}) }, [messages, busy])
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, close])
  async function send(e: FormEvent) {
    e.preventDefault()
    const content = draft.trim()
    if (!content || busy || !status?.enabled) return
    const next: Message[] = [...messages, {role: 'user' as const, content}].slice(-20)
    const context: Message[] = []
    let total = 0
    for (const message of [...next].reverse()) {
      const item = {...message, content: message.content.slice(0, 4000)}
      if (total + item.content.length > 16000) break
      context.unshift(item); total += item.content.length
    }
    setMessages(next); setDraft(''); setError(''); setBusy(true)
    try {
      const response = await api<{message: string}>('/ai/chat', {method: 'POST', body: JSON.stringify({messages: context})})
      setMessages(previous => [...previous, {role: 'assistant' as const, content: response.message}].slice(-20))
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '无法发送消息，请检查网络后重试。')
      setDraft(content)
      setMessages(previous => previous.slice(0, -1))
    }
    finally { setBusy(false) }
  }
  return <>
    {open && <button className="ai-backdrop" aria-label="关闭 AI 助手" onClick={close}/>}
    <aside id="ai-panel" className={'ai-panel panel' + (open ? ' ai-open' : '')} aria-label="AI 助手">
      <div className="ai-heading"><span className="heading-icon"><Bot size={19}/></span><div><h2>AI 助手</h2><p>{status?.enabled ? status.model || '已连接' : statusError ? '状态获取失败' : status ? '未配置' : '正在连接'}</p></div>
        <button className="icon-btn subtle" title="清空会话" aria-label="清空会话" disabled={busy || !messages.length} onClick={() => { setMessages([]); setError('') }}><Trash2 size={16}/></button>
        <button className="icon-btn subtle ai-close" aria-label="关闭 AI 助手" onClick={close}><X size={18}/></button>
      </div>
      <div className="ai-messages" aria-live="polite" aria-relevant="additions text">
        {!messages.length && <p className="ai-placeholder">{statusError ? '无法获取 AI 状态，请刷新页面重试。' : status && !status.enabled ? 'AI 服务尚未配置，请联系管理员。' : '询问环境数据、设备状态或历史趋势。'}</p>}
        {messages.map((message, i) => <div key={i} className={'ai-message ' + message.role}>
          <strong>{message.role === 'user' ? '你' : 'AI 助手'}</strong>
          {message.role === 'assistant'
            ? <Suspense fallback={<p className="ai-plain-reply">{message.content}</p>}>
                <AssistantMarkdown content={message.content}/>
              </Suspense>
            : <p>{message.content}</p>}
        </div>)}
        {busy && <p className="ai-placeholder" role="status">正在思考…</p>}
        <div ref={end}/>
      </div>
      <form className="ai-form" onSubmit={send}>
        {error && <p className="form-error" role="alert">{error}</p>}
        <label htmlFor="ai-input">向 AI 助手提问</label>
        <textarea id="ai-input" ref={input} value={draft} maxLength={4000} disabled={!status?.enabled || busy} placeholder="输入问题，Enter 发送" onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}/>
        <div><small>Shift + Enter 换行</small><button className="primary" disabled={!status?.enabled || busy || !draft.trim()} type="submit"><Send size={14}/>发送</button></div>
      </form>
    </aside>
  </>
}
