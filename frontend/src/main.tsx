import { StrictMode, lazy, Suspense, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { Activity, ChartNoAxesCombined, ChevronRight, CircuitBoard, LayoutDashboard, LogOut, Moon, Settings2, Sun, Bot } from 'lucide-react'
import { api, type Branding, type Snapshot, type User } from './api/client'
import { Empty, Logo } from './components/Common'
import AiPanel from './components/AiPanel'
import { useLive } from './hooks/useLive'
import Login from './pages/Login'
import './styles.css'

declare const __ZEMS_VERSION__: string

const Settings = lazy(() => import('./pages/Settings'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const HistoryPage = lazy(() => import('./pages/HistoryPage'))
const DeviceList = lazy(() => import('./pages/Devices').then(page => ({default: page.DeviceList})))
const DeviceDetail = lazy(() => import('./pages/Devices').then(page => ({default: page.DeviceDetail})))
const ChannelDetail = lazy(() => import('./pages/Devices').then(page => ({default: page.ChannelDetail})))
const SensorDetail = lazy(() => import('./pages/Devices').then(page => ({default: page.SensorDetail})))
const links = [
  {to: '/', name: '环境总览', icon: LayoutDashboard},
  {to: '/devices', name: '设备节点', icon: CircuitBoard},
  {to: '/history', name: '历史分析', icon: ChartNoAxesCombined},
  {to: '/settings', name: '系统设置', icon: Settings2},
]

function Console({user, logout, theme, toggleTheme}: {
  user: User; logout: () => void; theme: string; toggleTheme: () => void
}) {
  const live = useLive(true, logout)
  const [requested, setRequested] = useState<Snapshot | null>(null)
  const [logoutError, setLogoutError] = useState('')
  const [aiOpen, setAiOpen] = useState(false)
  const [aiRevision, setAiRevision] = useState(0)
  const page = useLocation()
  useEffect(() => { window.scrollTo(0, 0) }, [page.pathname])
  const active = page.pathname === '/settings' ? '系统设置' : page.pathname.startsWith('/history') ? '历史分析' : page.pathname === '/' ? '环境总览' : '设备节点'
  const snapshot = requested && (!live.snapshot || Date.parse(requested.generated_at) > Date.parse(live.snapshot.generated_at))
    ? requested : live.snapshot
  useEffect(() => {
    if (snapshot?.web_title) document.title = snapshot.web_title
  }, [snapshot?.web_title])
  const refresh = () => { api<Snapshot>('/snapshot').then(setRequested).catch(() => undefined) }
  const props = snapshot && {snapshot, theme, connection: live.connection, isAdmin: user.role === 'admin', refresh}

  async function signOut() {
    try { await api('/auth/logout', {method: 'POST'}); logout() }
    catch { setLogoutError('退出登录未完成，请重试。') }
  }

  return <div className="console">
    <aside className="sidebar">
      <Link to="/" className="brand-link" aria-label="返回总览"><Logo site={snapshot ?? undefined}/></Link>
      <nav aria-label="主导航">{links.filter(link => link.to !== '/settings' || user.role === 'admin').map(({to, name, icon: Icon}) => <NavLink aria-label={name} title={name} end={to === '/'} to={to} key={to}
        className={({isActive}) => 'nav-link ' + ((isActive || (to === '/devices' && /^\/(sensors|channels)\//.test(page.pathname))) ? 'current' : '')}>
        <Icon size={18}/><span>{name}</span>
      </NavLink>)}</nav>
      <div className="sidebar-bottom">
        <div className="profile"><div className="avatar">{user.username.slice(0, 1).toUpperCase()}</div>
          <div className="profile-name"><strong>{user.username}</strong><small>{user.role === 'admin' ? '管理员' : '观察员'}</small></div>
          <button type="button" className="icon-btn subtle" aria-label="退出登录" title="退出登录" onClick={signOut}><LogOut size={17}/></button>
        </div>
        {logoutError && <p role="alert" className="form-error">{logoutError}</p>}
      </div>
    </aside>
    <div className="workspace">
      <header className="topbar"><div className="breadcrumb"><span>监控控制台</span><ChevronRight size={13}/><strong>{active}</strong></div>
        <div className="topbar-right">
          <button className="icon-btn ai-toggle" aria-label="打开 AI 助手" aria-controls="ai-panel" aria-expanded={aiOpen} onClick={() => setAiOpen(value => !value)}><Bot size={18}/></button>
          <div className={'live-pill ' + live.status}><i/>{live.status === 'live' ? '实时连接' : live.status === 'degraded' ? '正在恢复连接' : '连接中'}</div>
          <button className="icon-btn theme" onClick={toggleTheme} title="切换显示主题" aria-label={theme === 'dark' ? '切换到亮色' : '切换到暗色'}>
            {theme === 'dark' ? <Sun size={18}/> : <Moon size={18}/>}
          </button>
          <button className="icon-btn mobile-logout" aria-label="退出登录" onClick={signOut}><LogOut size={17}/></button>
        </div>
      </header>
      <main className="main">
        {props ? <Suspense fallback={<div className="plot-state"><span className="loading-dot"/> 正在加载视图</div>}>
          <Routes>
            <Route path="/" element={<Dashboard {...props}/>}/>
            <Route path="/devices" element={<DeviceList {...props}/>}/>
            <Route path="/devices/:id" element={<DeviceDetail {...props}/>}/>
            <Route path="/channels/:id" element={<ChannelDetail {...props}/>}/>
            <Route path="/sensors/:id" element={<SensorDetail {...props}/>}/>
            <Route path="/history" element={<HistoryPage {...props}/>}/>
            {user.role === 'admin' && <Route path="/settings" element={<Settings refresh={refresh} onAiSaved={() => setAiRevision(value => value + 1)}/>}/>}
            <Route path="*" element={<Navigate to="/" replace/>}/>
          </Routes>
        </Suspense> : <Empty message={live.error || '正在读取采集数据'} action={live.error && <button className="secondary" onClick={refresh}>重新加载</button>}/>}
        <footer className="footer"><Activity size={14}/><span>{snapshot?.brand_title || snapshot?.web_title} · v{__ZEMS_VERSION__}</span>{snapshot && <span>历史留存 {snapshot.retention_days} 天</span>}</footer>
      </main>
    </div>
    <AiPanel statusRevision={aiRevision} open={aiOpen} close={() => setAiOpen(false)}/>
  </div>
}

function App() {
  const [user, setUser] = useState<User | null>(null)
  const [site, setSite] = useState<Branding>({web_title: document.title, brand_title: '', web_subtitle: ''})
  useEffect(() => {
    if (user) return
    const controller = new AbortController()
    api<Branding>('/site', {signal: controller.signal}).then(site => {
      if (!controller.signal.aborted) {
        document.title = site.web_title
        setSite(site)
      }
    }).catch(() => undefined)
    return () => controller.abort()
  }, [user])
  const [busy, setBusy] = useState(true)
  const [theme, setTheme] = useState(() => localStorage.getItem('zems-theme') === 'light' ? 'light' : 'dark')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('zems-theme', theme)
  }, [theme])
  useEffect(() => {
    const controller = new AbortController()
    api<User>('/auth/me', {signal: controller.signal}).then(setUser).catch(() => undefined)
      .finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [])
  return user ? <Console user={user} logout={() => setUser(null)} theme={theme}
    toggleTheme={() => setTheme(value => value === 'dark' ? 'light' : 'dark')}/> : <Login site={site} onLogin={setUser} busy={busy}/>
}

createRoot(document.getElementById('root')!).render(<StrictMode><BrowserRouter><App/></BrowserRouter></StrictMode>)
