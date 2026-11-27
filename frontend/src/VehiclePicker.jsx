import { useMemo, useState } from 'react'
import { useBack } from './backStack.js'
import Journal from './Journal.jsx'

const fmtDate = (iso) =>
  new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })

export default function VehiclePicker({ vehicles, onStart, onResume }) {
  const [q, setQ] = useState('')
  const [vehicle, setVehicle] = useState(null)
  const [session, setSession] = useState('')
  const [busy, setBusy] = useState(false)
  useBack(Boolean(vehicle), () => setVehicle(null))

  const list = useMemo(() => {
    const s = q.trim().toLowerCase()
    if (!s) return vehicles
    return vehicles.filter((v) =>
      [v.vehicle_id, v.garage_no, v.make, v.model, v.engine_model].filter(Boolean).join(' ').toLowerCase().includes(s))
  }, [q, vehicles])

  const choose = (v) => {
    setVehicle(v)
    setSession(v.sessions[v.sessions.length - 1].session_id) // по умолчанию последняя проверка
  }

  const go = async () => {
    setBusy(true)
    await onStart(vehicle.vehicle_id, session, 'Получить результат диагностики')
    setBusy(false)
  }

  if (vehicle) {
    return (
      <main className="page">
        <button className="link-btn" onClick={() => setVehicle(null)}>← Список машин</button>
        <div className="vcard selected">
          <div className="plate">{vehicle.vehicle_id}</div>
          <div>{vehicle.make} {vehicle.model || ''} · {vehicle.garage_no}</div>
          <div className="muted">Двигатель {vehicle.engine_model} · {vehicle.fuel}</div>
        </div>
        <Journal vehicleId={vehicle.vehicle_id} onResume={onResume} />
        <h3>Новая диагностика — проверка</h3>
        <div className="sessions">
          {vehicle.sessions.slice().reverse().map((s) => (
            <label key={s.session_id} className={'session' + (session === s.session_id ? ' active' : '')}>
              <input type="radio" name="session" checked={session === s.session_id} onChange={() => setSession(s.session_id)} />
              <span>{fmtDate(s.checked_at)}</span>
              <span className="muted">{s.session_id}</span>
            </label>
          ))}
        </div>
        <button className="big-btn" disabled={busy || !session} onClick={go}>
          {busy ? 'Запуск…' : 'Получить результат диагностики'}
        </button>
      </main>
    )
  }

  return (
    <main className="page">
      <input className="search" placeholder="Госномер, гаражный номер, марка…" value={q} onChange={(e) => setQ(e.target.value)} />
      <div className="vlist">
        {list.map((v) => (
          <button key={v.vehicle_id} className="vcard" onClick={() => choose(v)}>
            <div className="plate">{v.vehicle_id}</div>
            <div>{v.make} {v.model || ''} · {v.garage_no}</div>
            <div className="muted">{v.engine_model}</div>
          </button>
        ))}
        {!list.length && <div className="muted">Ничего не найдено</div>}
      </div>
    </main>
  )
}
