import { useState, type FormEvent } from 'react'
import { ArrowRight, Eye, EyeOff, LockKeyhole, RadioTower } from 'lucide-react'
import { api, type Branding, type User } from '../api/client'
import { Logo } from '../components/Common'

export default function Login({onLogin, busy, site}: {site: Branding; onLogin: (user: User) => void; busy: boolean}) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [visible, setVisible] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault()
    setSending(true); setError('')
    try {
      onLogin(await api<User>('/auth/login', {method: 'POST', body: JSON.stringify({username, password})}))
    } catch (reason) { setError(reason instanceof Error ? reason.message : '登录失败') }
    finally { setSending(false) }
  }
  return <main className="login-shell">
    <section className="login-art" aria-hidden="true">
      <Logo site={site}/>
      <div className="radar"><div className="radar-ring ring-outer"/><div className="radar-ring ring-mid"/>
        <div className="radar-ring ring-inner"/><div className="radar-core"><RadioTower size={51} strokeWidth={1.4}/></div>
        <i className="radar-point point-one"/><i className="radar-point point-two"/><i className="radar-point point-three"/>
      </div>
      <div className="art-caption"><p>{site.web_title}</p><span>{site.web_subtitle}</span></div>
    </section>
    <section className="login-form">
      <div className="mobile-brand"><Logo site={site}/></div>
      <form onSubmit={submit}>
        <div className="heading-icon"><LockKeyhole size={21}/></div><h1>登录控制台</h1>
        <p>使用授权账户访问监控数据</p>
        <label>用户名<input name="username" value={username} onChange={event => setUsername(event.target.value)}
          autoComplete="username" maxLength={64} required placeholder="输入用户名"/></label>
        <label>密码<span className="password-wrap">
          <input name="password" type={visible ? 'text' : 'password'} value={password}
            onChange={event => setPassword(event.target.value)} autoComplete="current-password" maxLength={256}
            required placeholder="输入密码"/>
          <button type="button" className="icon-btn" onClick={() => setVisible(value => !value)} aria-label={visible ? '隐藏密码' : '显示密码'}>
            {visible ? <EyeOff size={17}/> : <Eye size={17}/>}
          </button></span></label>
        {error && <div role="alert" className="form-error">{error}</div>}
        <button className="primary login-button" disabled={busy || sending}>{sending ? '正在登录…' : '登录'} <ArrowRight size={18}/></button>
      </form>
    </section>
  </main>
}
