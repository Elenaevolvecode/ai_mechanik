import { useEffect, useState } from 'react'
import { api } from './api.js'
import VehiclePicker from './VehiclePicker.jsx'
import Chat from './Chat.jsx'

export default function App() {
  const [vehicles, setVehicles] = useState([])
  const [config, setConfig] = useState(null)
  const [error, setError] = useState('')
  const [conv, setConv] = useState(null) // {conversation_id, vehicle, session_id}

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

  const reset = () => {
    sessionStorage.removeItem('conv')
    setConv(null)
  }

  return (
    <div className="app">
      <header className="topbar">
        <span className="logo">🔧 Цифровой механик</span>
        {conv && <button className="link-btn" onClick={reset}>Другая машина</button>}
      </header>
      {error && <div className="alert">{error}</div>}
      {conv ? (
        <Chat key={conv.conversation_id} conv={conv} config={config} />
      ) : (
        <VehiclePicker vehicles={vehicles} onStart={start} />
      )}
    </div>
  )
}
