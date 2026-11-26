import { useEffect, useState } from 'react'
import { api } from './api.js'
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
  const [mode, setMode] = useState(() => (location.hash === '#chief' ? 'chief' : 'mechanic'))
  const [lang, setLang] = useState(() => { try { return localStorage.getItem('lang') || 'ru' } catch { return 'ru' } })
  const changeLang = (l) => { setLang(l); try { localStorage.setItem('lang', l) } catch { /* приватный режим */ } }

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
      {error && <div className="alert">{error}</div>}
      <nav className="modes">
        <button className={mode === 'mechanic' ? 'active' : ''} onClick={() => switchMode('mechanic')}>🔧 Механик</button>
        <button className={mode === 'chief' ? 'active' : ''} onClick={() => switchMode('chief')}>👷 Главный механик</button>
      </nav>
      {mode === 'chief' ? (
        <Dashboard onOpenChat={openFromDashboard} />
      ) : conv ? (
        <Chat key={conv.conversation_id} conv={conv} config={config} lang={lang} />
      ) : (
        <VehiclePicker vehicles={vehicles} onStart={start} />
      )}
    </div>
  )
}
