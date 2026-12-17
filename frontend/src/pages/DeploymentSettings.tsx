import { Database, KeyRound, Network, Server } from 'lucide-react'

export interface Deployment {
  retention_days: number
  web_host: string
  web_port: number
  web_origin: string | null
  secure_cookie: boolean
  mqtt_host: string
  mqtt_port: number
  mqtt_base_topic: string
  mqtt_client_id: string
  mqtt_tls: boolean
  mqtt_ca_file: string | null
  mqtt_session_seconds: number
  telemetry_mode: 'snapshot' | 'reported'
}
export type Secrets = Record<'database_url' | 'mqtt_username' | 'mqtt_password', boolean>

export default function DeploymentSettings({draft, configured, edit}: {
  draft: Deployment; configured: Secrets; edit: (values: Partial<Deployment>) => void
}) {
  const locked = configured.mqtt_username || configured.mqtt_password
  function number(key: 'web_port' | 'mqtt_port' | 'mqtt_session_seconds' | 'retention_days', title: string,
    min: number, max?: number, disabled = false) {
    return <label>{title}<input type="number" disabled={disabled} required min={min} max={max} step={1}
      value={Number.isNaN(draft[key]) ? '' : draft[key]} onChange={e => edit({[key]: e.target.valueAsNumber})}/></label>
  }
  function text(key: 'web_host' | 'web_origin' | 'mqtt_host' | 'mqtt_base_topic' | 'mqtt_client_id' | 'mqtt_ca_file',
    title: string, placeholder?: string, disabled = false) {
    return <label>{title}<input disabled={disabled} required={!placeholder} autoComplete="off"
      value={draft[key] ?? ''} placeholder={placeholder} onChange={e => edit({[key]: e.target.value || (placeholder ? null : '')})}/></label>
  }
  return <>
    <section className="panel" id="retention">
      <h2><Database size={18}/>历史数据</h2>
      <div className="deployment-grid">
        {number('retention_days', '历史保留天数', 1)}
        <p>查询范围保存后立即调整。缩短期限后，清理任务将永久删除超期记录。延长期限无法恢复已删除的数据。</p>
      </div>
    </section>
    <section className="panel" id="mqtt">
      <h2><Network size={18}/>MQTT 采集<span>重启采集器生效</span></h2>
      <div className="deployment-grid">
        {text('mqtt_host', 'Broker 主机', undefined, locked)}
        {number('mqtt_port', 'Broker 端口', 1, 65535, locked)}
        {text('mqtt_base_topic', 'Zigbee2MQTT 基础主题')}
        {text('mqtt_client_id', '客户端 ID')}
        {number('mqtt_session_seconds', '会话有效期（秒）', 60, 604800)}
        <label>遥测模式<select value={draft.telemetry_mode}
          onChange={e => edit({telemetry_mode: e.target.value as Deployment['telemetry_mode']})}>
          <option value="snapshot">snapshot · 缓存快照</option>
          <option value="reported">reported · 独立上报</option>
        </select></label>
        <label className="setting-toggle">使用 TLS 加密<input type="checkbox" role="switch" disabled={locked}
          checked={draft.mqtt_tls} onChange={e => edit({mqtt_tls: e.target.checked})}/></label>
        {text('mqtt_ca_file', 'CA 证书文件', '留空使用系统信任链', locked)}
        <p className="full">基础主题不带 /#。客户端 ID 在 Broker 内应唯一。仅在已关闭缓存并确认逐项上报时使用 reported。证书填写 configs 下的 .pem 文件名。</p>
        {locked && <p className="full">已设置 MQTT 凭据。为防止已有凭据发送至其他服务器，连接目标及 TLS 由服务器配置管理。</p>}
      </div>
    </section>
    <section className="panel" id="web">
      <h2><Server size={18}/>Web 服务<span>重启 Web 生效</span></h2>
      <div className="deployment-grid">
        {text('web_host', '监听地址')}
        {number('web_port', '监听端口', 1, 65535)}
        {text('web_origin', '浏览器来源 Origin', '留空自动检测')}
        <label className="setting-toggle">仅 HTTPS 发送 Cookie<input type="checkbox" role="switch"
          checked={draft.secure_cookie} onChange={e => edit({secure_cookie: e.target.checked})}/></label>
        <p className="full">反向代理请填写包含协议和端口的完整来源。错误的来源、监听地址或 Cookie 策略可能导致无法登录。</p>
      </div>
    </section>
    <section className="panel">
      <h2><KeyRound size={18}/>服务器机密<span>仅服务器可修改</span></h2>
      <div className="secret-list">
        {([['database_url', 'PostgreSQL 连接'], ['mqtt_username', 'MQTT 用户名'], ['mqtt_password', 'MQTT 密码']] as const)
          .map(([key, label]) => <div key={key}>{label}<strong>{configured[key] ? '已配置' : '未配置'}</strong></div>)}
      </div>
      <p className="settings-note">由服务器管理员在 configs/secrets.env 中维护。网页只显示配置状态。</p>
    </section>
  </>
}
