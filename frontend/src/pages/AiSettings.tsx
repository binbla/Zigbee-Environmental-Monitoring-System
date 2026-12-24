import { useEffect, useState, type FormEvent } from 'react'
import { Bot, Save } from 'lucide-react'
import { api, ApiError } from '../api/client'

const reasoningLevels = [
  ['none', '关闭'], ['minimal', '最少'], ['low', '低'],
  ['medium', '中'], ['high', '高'], ['xhigh', '极高'],
] as const
type ReasoningEffort = typeof reasoningLevels[number][0]

interface RuntimeOptions {
  reasoning_effort: ReasoningEffort | null
  temperature: number | null
  max_completion_tokens: number | null
  timeout_seconds: number | null
}

const defaults: RuntimeOptions = {
  reasoning_effort: null, temperature: null, max_completion_tokens: null, timeout_seconds: null,
}

const numericRuntimeFields = [
  {name: 'temperature', label: '温度', min: 0, max: 2, step: 0.01, placeholder: '端点默认'},
  {name: 'max_completion_tokens', label: '最大输出 Token', min: 1, max: 131072, step: 1, placeholder: '端点默认'},
  {name: 'timeout_seconds', label: '上游请求超时（秒）', min: 1, max: 180, step: 1, placeholder: '15'},
] as const

interface AiSettingsRecord {
  chat_url: string
  model: string
  key_configured: boolean
  runtime: RuntimeOptions
  system_prompt: string
}

export default function AiSettings({onSaved}: {onSaved: () => void}) {
  const [record, setRecord] = useState<AiSettingsRecord>()
  const [url, setUrl] = useState('')
  const [model, setModel] = useState('')
  const [key, setKey] = useState('')
  const [prompt, setPrompt] = useState('')
  const [runtime, setRuntime] = useState<RuntimeOptions>(defaults)
  const [clearKey, setClearKey] = useState(false)
  const [saving, setSaving] = useState(false)
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)

  function adopt(value: AiSettingsRecord) {
    setRecord(value)
    setUrl(value.chat_url)
    setModel(value.model)
    setRuntime(value.runtime ?? defaults)
    setPrompt(value.system_prompt ?? '')
    setKey('')
    setClearKey(false)
  }

  useEffect(() => {
    const controller = new AbortController()
    setError('')
    api<AiSettingsRecord>('/ai/settings', {signal: controller.signal}).then(value => {
      if (!controller.signal.aborted) adopt(value)
    }).catch(reason => {
      if (!controller.signal.aborted) setError(reason.message)
    })
    return () => controller.abort()
  }, [attempt])

  const endpoint = url.trim()
  const modelName = model.trim()
  const savedRuntime = record?.runtime ?? defaults
  const runtimeChanged = (Object.keys(defaults) as (keyof RuntimeOptions)[])
    .some(field => runtime[field] !== savedRuntime[field])
  const systemPrompt = prompt.trim() ? prompt : ''
  const changed = record && (endpoint !== record.chat_url || modelName !== record.model
    || !!key || clearKey || runtimeChanged || systemPrompt !== (record.system_prompt ?? ''))
  const complete = Boolean(endpoint) === Boolean(modelName)
  const needsKeyDecision = Boolean(record?.key_configured && endpoint && endpoint !== record.chat_url && !key && !clearKey)

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!changed || !complete || needsKeyDecision || saving) return
    setSaving(true)
    setError('')
    setSaved(false)
    try {
      const result = await api<AiSettingsRecord>('/ai/settings', {
        method: 'PUT',
        body: JSON.stringify({chat_url: endpoint, model: modelName, api_key: clearKey ? null : key || undefined, runtime, system_prompt: systemPrompt}),
      })
      adopt(result)
      setSaved(true)
      onSaved()
    } catch (reason) {
      setError(reason instanceof ApiError ? reason.message : '无法保存 AI 设置')
    } finally {
      setSaving(false)
    }
  }

  return <form className="settings ai-settings" onSubmit={submit}>
    <section className="panel" aria-labelledby="ai-settings-heading">
      <h2 id="ai-settings-heading"><Bot size={18}/>AI 助手配置
        {record && <span>{record.chat_url && record.model ? '已启用' : '未启用'}</span>}
      </h2>
      {record ? <fieldset disabled={saving} onChange={() => {setSaved(false); setError('')}}>
        <div className="deployment-grid">
          <label className="full">对话端点
            <input type="url" value={url} placeholder="https://api.example.com/v1/chat/completions"
              maxLength={2048} onChange={event => setUrl(event.target.value)} />
            <small>支持 OpenAI 兼容服务根地址、以 /v1 结尾的基础地址和完整 Chat Completions URL。</small>
          </label>
          <label>模型
            <input value={model} maxLength={256} onChange={event => setModel(event.target.value)} />
          </label>
          <label>API Key
            <input type="password" autoComplete="new-password" value={key} maxLength={4096}
              placeholder={record.key_configured ? '已配置，留空保留' : '未配置，可选'}
              disabled={clearKey} onChange={event => setKey(event.target.value)} />
          </label>
          {record.key_configured && <label className="ai-clear-key full">
            <input type="checkbox" checked={clearKey} onChange={event => {
              setClearKey(event.target.checked)
              if (event.target.checked) setKey('')
            }} />清除已保存的 API Key
          </label>}
        </div>
        <div className="ai-prompt">
          <label htmlFor="ai-system-prompt">系统提示词</label>
          <textarea id="ai-system-prompt" rows={5} maxLength={8000} value={prompt}
            aria-describedby="ai-system-prompt-hint" onChange={event => setPrompt(event.target.value)}
            placeholder="例如：回答监测数据问题前，先调用对应工具核实数据。"/>
          <p id="ai-system-prompt-hint" className="settings-note">应用于保存后的每次对话请求。留空时不发送自定义系统提示词。</p>
        </div>
        <div className="ai-runtime" aria-labelledby="ai-runtime-heading">
          <h3 id="ai-runtime-heading">运行参数</h3>
          <div className="deployment-grid ai-runtime-grid">
            <label>思考强度
              <select value={runtime.reasoning_effort ?? ''} onChange={event => {
                const level = reasoningLevels.find(([name]) => name === event.target.value)
                setRuntime(current => ({...current, reasoning_effort: level?.[0] ?? null}))
              }}>
                <option value="">端点默认</option>
                {reasoningLevels.map(([name, label]) => <option key={name} value={name}>{label}</option>)}
              </select>
            </label>
            {numericRuntimeFields.map(({name, label, min, max, step, placeholder}) => <label key={name}>{label}
              <input type="number" min={min} max={max} step={step} placeholder={placeholder}
                value={runtime[name] ?? ''} onChange={event => {
                  const value = event.target.value ? event.target.valueAsNumber : null
                  setRuntime(current => ({...current, [name]: value}))
                }}/>
            </label>)}
          </div>
          <p className="settings-note">仅设置当前模型支持的参数。思考强度、温度和 Token 上限留空时使用端点默认值。超时留空时，每次上游请求的连接和读取超时为 15 秒。</p>
        </div>
        <p className="settings-note">{needsKeyDecision
          ? '更换端点时，请输入新端点的 API Key，或选择清除旧 Key。'
          : '清空端点和模型并保存可停用 AI 助手。'}</p>
        <div className="settings-actions">
          <span role="status">{saved ? '已保存并生效' : ''}</span>
          <button type="submit" className="primary" disabled={!changed || !complete || needsKeyDecision}>
            <Save size={15}/>{saving ? '正在保存' : '保存 AI 设置'}
          </button>
        </div>
      </fieldset> : !error && <p className="settings-note" role="status">正在读取 AI 设置</p>}
      {error && <p className="form-error" role="alert">{error} {!record && <button className="secondary"
        type="button" onClick={() => setAttempt(value => value + 1)}>重新加载</button>}</p>}
    </section>
  </form>
}
