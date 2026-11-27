import { useEffect, useState } from 'react'
import { api, getMechanic } from './api.js'
import Login, { LEVELS, LevelPicker } from './Login.jsx'
import VehiclePicker from './VehiclePicker.jsx'
import Chat from './Chat.jsx'
import Dashboard from './Dashboard.jsx'
import { LANGS } from './voice.js'
import { useBack } from './backStack.js'

export default function App() {
  const [vehicles, setVehicles] = useState([])
  const [config, setConfig] = useState(null)
  const [error, setError] = useState('')
  const [conv, setConv] = useState(null) // {conversation_id, vehicle, session_id}
  const [mechanic, setMechanic] = useState(getMechanic)
  const saveMechanic = (m) => { setMechanic(m); try { localStorage.setItem('mechanic', JSON.stringify(m)) } catch { /* приватный режим */ } }
  const pickLevel = async (level) => {
    try { saveMechanic(await api.setLevel(level)) } catch (e) { setError(e.message) }
  }
  const logout = () => { try { localStorage.removeItem('mechanic') } catch { /* */ } ; sessionStorage.removeItem('conv'); setConv(null); setMechanic(null) }
  const [mode, setMode] = useState(() => (location.hash === '#chief' ? 'chief' : 'mechanic'))
  const [lang, setLang] = useState(() => { try { return localStorage.getItem('lang') || 'ru' } catch { return 'ru' } })
  const changeLang = (l) => { setLang(l); try { localStorage.setItem('lang', l) } catch { /* приватный режим */ } }

  useEffect(() => {  // согласие должно быть в БД сервера (например, после переустановки стенда — войти заново)
    if (mechanic) api.me().then(saveMechanic).catch(() => logout())
  }, [])

  useEffect(() => {
    api.vehicles().then(setVehicles).catch((e) => setError(e.message))
    api.config().then(setConfig).catch(() => {})
    const saved = sessionStorage.getItem('conv')
    if (saved) api.conversation(saved).then(setConv).catch(() => sessionStorage.removeItem('conv'))
  }, [])

  const start = async (vehicleId, sessionId, firstMessage) => {
    setError('')
    try {
      const c = await api.start(vehicleId, sessionId)
      sessionStorage.setItem('conv', c.conversation_id)
      setConv({ ...c, messages: [], firstMessage })
    } catch (e) {
      setError(e.message)
    }
  }

  const resume = async (conversationId, opts = {}) => {
    setError('')
    try {
      const c = await api.conversation(conversationId)
      sessionStorage.setItem('conv', c.conversation_id)
      setConv({ ...c, resumed: !opts.history })   // «Продолжить» — сразу к «Ходу ремонта»; «Открыть историю» — просто лента
    } catch (e) { setError(e.message) }
  }

  useBack(Boolean(conv), () => { sessionStorage.removeItem('conv'); setConv(null) })
  useBack(mode === 'chief', () => { setMode('mechanic'); history.replaceState(history.state, '', '#') })

  const switchMode = (m) => {
    setMode(m)
    history.replaceState(history.state, '', m === 'chief' ? '#chief' : '#')
  }
  const openFromDashboard = (vehicleId, sessionId) => {
    switchMode('mechanic')
    start(vehicleId, sessionId, 'Получить результат диагностики')
  }

  const reset = () => {
    sessionStorage.removeItem('conv')
    setConv(null)
  }

  return (
    <div className="app">
      <header className="topbar">
        <button className="logo" onClick={() => switchMode(mode === 'chief' ? 'mechanic' : 'chief')}
          title="Переключить режим">{mode === 'chief' ? '👷 Главный механик' : '🔧 Цифровой механик'}</button>
        <div className="topbar-right">
          <select className="lang-select" value={lang} onChange={(e) => changeLang(e.target.value)} aria-label="Язык">
            {LANGS.map((l) => <option key={l.code} value={l.code}>🌐 {l.label}</option>)}
          </select>
          {mode === 'mechanic' && conv && <button className="link-btn" onClick={reset}>Другая машина</button>}
        </div>
      </header>
      {mechanic && (
        <div className="userbar">
          <span>👤 {mechanic.name}</span>
          {mechanic.level && (
            <button className="level-toggle" onClick={() => pickLevel(mechanic.level === 'expert' ? 'novice' : 'expert')}
              title="Сменить режим подробности">{LEVELS[mechanic.level].icon} {mechanic.level === 'expert' ? 'Опытный' : 'Новичок'} ⇄</button>
          )}
          <button className="link-btn" onClick={logout}>Выйти</button>
        </div>
      )}
      {error && <div className="alert">{error}</div>}
      {!mechanic ? <Login onLogin={saveMechanic} /> : !mechanic.level ? <LevelPicker onPick={pickLevel} /> : <>
      <nav className="modes">
        <button className={mode === 'mechanic' ? 'active' : ''} onClick={() => switchMode('mechanic')}>🔧 Механик</button>
        <button className={mode === 'chief' ? 'active' : ''} onClick={() => switchMode('chief')}>👷 Главный механик</button>
      </nav>
      {mode === 'chief' ? (
        <Dashboard onOpenChat={openFromDashboard} />
      ) : conv ? (
        <Chat key={conv.conversation_id} conv={conv} config={config} lang={lang} />
      ) : (
        <VehiclePicker vehicles={vehicles} onStart={start} onResume={resume} />
      )}
      </>}
    </div>
  )
}
