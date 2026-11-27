import { useEffect, useState } from 'react'
import TrendChart from './TrendChart.jsx'
import { useBack } from './backStack.js'

// B3: панель главного механика — сводка по парку, приоритетный список, история машины по клику
const ST = {
  quarantine: { icon: '🔴', cls: 'bad' },
  attention: { icon: '🟡', cls: 'warn' },
  ok: { icon: '🟢', cls: 'ok' },
}
const fmt = (iso) => new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })

function Spark({ scores }) {
  const pts = scores.map((s, i) => [i, s]).filter(([, s]) => s != null)
  if (pts.length < 2) return null
  const W = 64, H = 24, n = scores.length - 1 || 1
  const xy = pts.map(([i, s]) => `${(i / n) * (W - 4) + 2},${H - 2 - s * (H - 4)}`)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="spark" aria-hidden="true">
      <polyline points={xy.join(' ')} />
      <circle cx={xy[xy.length - 1].split(',')[0]} cy={xy[xy.length - 1].split(',')[1]} r="2.5" />
    </svg>
  )
}

function WarmupButton() {
  const [state, setState] = useState(null) // null | 'busy' | результат | {error}
  const run = async () => {
    setState('busy')
    try {
      const token = new URLSearchParams(location.search).get('token')
      const r = await fetch('/api/admin/warmup' + (token ? `?token=${encodeURIComponent(token)}` : ''), { method: 'POST' })
      const d = await r.json()
      setState(r.ok ? d : { error: d.detail || `Ошибка ${r.status}` })
    } catch (e) { setState({ error: e.message }) }
  }
  return (
    <div className="warmup">
      <button onClick={run} disabled={state === 'busy'}>{state === 'busy' ? 'Прогрев… (до минуты)' : '🔥 Прогрев перед демо'}</button>
      {state && state !== 'busy' && (state.error
        ? <div className="alert">{state.error}</div>
        : <div className="muted small">Готово за {state.seconds} с: {state.checks.map((c) => `${c.vehicle_id}${c.level === "novice" ? " (новичок)" : ""} ${c.error ? '✗' : c.cached ? '✓ (из кэша)' : '✓'}`).join(', ')}</div>)}
    </div>
  )
}

function SupportRequests() {
  const [rows, setRows] = useState(null)
  useEffect(() => { fetch('/api/support_requests').then((r) => r.json()).then(setRows).catch(() => setRows([])) }, [])
  if (!rows) return null
  return (
    <section className="card-box support-list">
      <h3>📨 Запросы в техподдержку</h3>
      <div className="muted small">Противоречия в руководствах, которые нельзя разрешить по самим руководствам. Техподдержка передаёт их производителю двигателя.</div>
      {rows.length ? rows.map((r) => (
        <details key={r.number} className="support-item">
          <summary><b>{r.number}</b> · {r.vehicle_id} · {fmt(r.created_at)}{r.mechanic ? ` · ${r.mechanic}` : ''} · {r.status === 'new' ? 'новый' : r.status}</summary>
          <div><b>Вопрос:</b> {r.question || '—'}</div>
          <div className="muted">{r.payload?.vehicle?.make} {r.payload?.vehicle?.model || ''} · {r.payload?.vehicle?.engine_model} · проверка {r.session_id}</div>
          <ol>{(r.payload?.quotes || []).map((q, i) => <li key={i}>«{q.quote}» — {q.manual}, стр. {q.pdf_page}</li>)}</ol>
          <div className="muted small">Кому: {r.payload?.send_to}</div>
        </details>
      )) : <div className="muted">Запросов пока нет</div>}
    </section>
  )
}

export default function Dashboard({ onOpenChat }) {
  const [data, setData] = useState(null)
  const [filter, setFilter] = useState('problem')
  const [sel, setSel] = useState(null)
  const [detail, setDetail] = useState(null)
  const [err, setErr] = useState('')
  useBack(Boolean(sel), () => setSel(null))

  useEffect(() => {
    fetch('/api/fleet').then((r) => r.json()).then(setData).catch((e) => setErr(e.message))
  }, [])
  useEffect(() => {
    if (!sel) return setDetail(null)
    fetch(`/api/vehicles/${sel.vehicle_id}`).then((r) => r.json()).then(setDetail).catch(() => setDetail(null))
  }, [sel])

  if (err) return <div className="alert">{err}</div>
  if (!data) return <main className="page"><div className="muted">Загрузка сводки…</div></main>

  if (sel) {
    return (
      <main className="page">
        <button className="link-btn" onClick={() => setSel(null)}>← Сводка по парку</button>
        <div className={'fleet-item detail ' + ST[sel.status].cls}>
          <div className="plate">{sel.vehicle_id}</div>
          <div>{sel.make} {sel.model || ''} · {sel.garage_no} · {sel.engine_model}</div>
          <div className="fleet-status">{ST[sel.status].icon} <b>{sel.status_title}</b></div>
          <div>{sel.reason}</div>
          <div className="muted">Последняя проверка {fmt(sel.last_checked_at)} ({sel.last_session_id})</div>
        </div>
        <div className="verdict-body card-box">
          <TrendChart vehicleId={sel.vehicle_id} sessionId={sel.last_session_id} />
          <section className="vblock">
            <h4>📝 Заявки</h4>
            {detail?.tickets?.length ? (
              <ul>{detail.tickets.map((t) => <li key={t.ticket_id}><b>{t.ticket_id}</b> · {t.anomaly_type} · приоритет {t.urgency} · {fmt(t.created_at)} ({t.session_id})</li>)}</ul>
            ) : <div className="muted">Заявок через агента пока не было</div>}
          </section>
        </div>
        <button className="big-btn" onClick={() => onOpenChat(sel.vehicle_id, sel.last_session_id)}>Открыть диагностику последней проверки</button>
      </main>
    )
  }

  const list = data.vehicles.filter((v) =>
    filter === 'all' ? true : filter === 'problem' ? v.status !== 'ok' : v.status === filter)

  return (
    <main className="page">
      <h2 className="dash-title">Состояние парка</h2>
      <div className="tiles">
        {['quarantine', 'attention', 'ok'].map((k) => (
          <button key={k} className={'tile ' + ST[k].cls + (filter === k ? ' active' : '')}
            onClick={() => setFilter(filter === k ? 'problem' : k)}>
            <span className="tile-num">{data.counts[k]}</span>
            <span className="tile-label">{ST[k].icon} {data.titles[k]}</span>
          </button>
        ))}
      </div>
      <div className="filter-row">
        {[['problem', 'Требуют действий'], ['all', 'Все машины']].map(([k, t]) => (
          <button key={k} className={filter === k ? 'active' : ''} onClick={() => setFilter(k)}>{t}</button>
        ))}
        <span className="muted">{list.length} ТС · заявок через агента: {data.tickets_total}</span>
      </div>
      <div className="vlist">
        {list.map((v) => (
          <button key={v.vehicle_id} className={'fleet-item ' + ST[v.status].cls} onClick={() => setSel(v)}>
            <div className="fleet-top">
              <span className="plate">{v.vehicle_id}</span>
              <Spark scores={v.scores} />
            </div>
            <div className="fleet-status">{ST[v.status].icon} <b>{v.status_title}</b> · <span className="muted">{fmt(v.last_checked_at)}</span></div>
            <div className="fleet-reason">{v.reason}</div>
            <div className="muted">{v.make} {v.model || ''} · {v.engine_model}{v.tickets ? ` · заявок: ${v.tickets}` : ''}</div>
          </button>
        ))}
      </div>
      <SupportRequests />
      <WarmupButton />
    </main>
  )
}
