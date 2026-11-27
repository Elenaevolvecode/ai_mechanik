import { useEffect, useState } from 'react'
import { api } from './api.js'

const fmt = (iso) => (iso ? new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '')
const KIND = { question: '💬', step: '✅', ticket: '📝', support: '📨' }
const DECISION = { repair: '🔴 ремонт', recheck: '🟡 передиагностика', mismatch: '🟡 вероятная ошибка данных', normal: '🟢 норма', failed: '⚪ сбой записи' }

// Журнал ремонта по машине: кто и что делал; новый механик продолжает с того же места
export default function Journal({ vehicleId, onResume }) {
  const [j, setJ] = useState(null)
  useEffect(() => { api.journal(vehicleId).then(setJ).catch(() => setJ({ conversations: [], events: [] })) }, [vehicleId])
  if (!j) return <div className="muted">Загрузка журнала…</div>
  if (!j.conversations.length && !j.events.length) return <div className="journal muted">📒 Журнал ремонта пуст — по этой машине ещё не работали.</div>
  return (
    <section className="journal card-box">
      <h3>📒 Журнал ремонта</h3>
      {j.conversations.slice(0, 5).map((c) => (
        <div key={c.conversation_id} className="journal-conv">
          <div><b>{c.session_id}</b> · {DECISION[c.decision] || 'без диагностики'} · {fmt(c.updated_at)}</div>
          <div className="muted small">
            {c.mechanics.length ? `Механики: ${c.mechanics.join(', ')}` : 'Механик не указан'} · вопросов {c.questions_total}
            {c.steps_total ? ` · шагов выполнено ${c.steps_done} из ${c.steps_total}` : ''}
          </div>
          {c.questions.length > 0 && <div className="small">Последний вопрос: «{c.questions[c.questions.length - 1].text}»</div>}
          <button className="resume-btn" onClick={() => onResume(c.conversation_id)}>▶ Продолжить с этого места</button>
        </div>
      ))}
      {j.events.length > 0 && (
        <details className="journal-events">
          <summary>Хронология ({j.events.length})</summary>
          <ul>{j.events.map((e, i) => (
            <li key={i}>{KIND[e.kind]} {fmt(e.ts)} · <b>{e.who || 'механик'}</b> · {e.text} <span className="muted">({e.session_id})</span></li>
          ))}</ul>
        </details>
      )}
    </section>
  )
}

export function StepsPanel({ convId, refreshKey }) {
  const [steps, setSteps] = useState([])
  useEffect(() => { api.steps(convId).then(setSteps).catch(() => setSteps([])) }, [convId, refreshKey])
  if (!steps.length) return null
  const toggle = async (s) => {
    try { setSteps(await api.markStep(convId, s.idx, !s.done)) } catch (e) { alert(e.message) }
  }
  const done = steps.filter((s) => s.done).length
  return (
    <section className="steps card-box">
      <h4>📒 Ход ремонта: выполнено {done} из {steps.length}</h4>
      {steps.map((s) => (
        <label key={s.idx} className={'step' + (s.done ? ' done' : '')}>
          <input type="checkbox" checked={s.done} onChange={() => toggle(s)} />
          <span>{s.text}{s.done && <span className="muted small"> — {s.done_by || 'механик'}, {fmt(s.done_at)}</span>}</span>
        </label>
      ))}
    </section>
  )
}
