import { useEffect, useState } from 'react'
import { api } from './api.js'

const fmt = (iso) => (iso ? new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '')
const DECISION = { repair: '🔴 ремонт', recheck: '🟡 передиагностика', mismatch: '🟡 вероятная ошибка данных', normal: '🟢 норма', failed: '⚪ сбой записи' }

// Журнал ремонта по машине: одна запись на проверку; внутри — все механики, кто что делал; продолжить с того же места
const ACT = { question: '💬 спросил', step: '✅ отметил шаг', step_undo: '↩️ снял отметку', ticket: '📝', support: '📨' }
export default function Journal({ vehicleId, onResume }) {
  const [j, setJ] = useState(null)
  useEffect(() => { api.journal(vehicleId).then(setJ).catch(() => setJ({ sessions: [] })) }, [vehicleId])
  if (!j) return <div className="muted">Загрузка журнала…</div>
  if (!j.sessions.length) return <div className="journal muted">📒 Журнал ремонта пуст — по этой машине ещё не работали.</div>
  return (
    <section className="journal card-box">
      <h3>📒 Журнал ремонта</h3>
      {j.sessions.map((e) => {
        const done = e.steps.filter((s) => s.done).length
        return (
          <div key={e.session_id} className="journal-conv">
            <div><b>Проверка {e.session_id}</b> · {DECISION[e.decision] || 'без диагностики'} · {fmt(e.updated_at)}</div>
            <div className="small">
              {e.mechanics.map((m) => (
                <div key={m.name}>👤 <b>{m.name}</b>: {[m.questions && `вопросов ${m.questions}`, m.steps && `шагов ${m.steps}`,
                  m.tickets && `заявок ${m.tickets}`, m.support && `запросов ${m.support}`].filter(Boolean).join(', ') || 'открывал'}
                  <span className="muted"> · {fmt(m.first)}{m.last !== m.first ? `–${fmt(m.last)}` : ''}</span></div>
              ))}
            </div>
            {e.steps.length > 0 && <div className="small">Шаги ремонта: выполнено {done} из {e.steps.length}</div>}
            <details className="journal-events">
              <summary>Кто что делал ({e.activity.length})</summary>
              <ul>{e.activity.map((x, i) => (
                <li key={i}>{fmt(x.ts)} · <b>{x.who || 'механик'}</b> {ACT[x.kind] || ''} {x.kind === 'question' ? `«${x.text}»` : x.text}</li>
              ))}</ul>
            </details>
            {e.resume_id && <button className="resume-btn" onClick={() => onResume(e.resume_id)}>▶ Продолжить с этого места</button>}
          </div>
        )
      })}
    </section>
  )
}

export function StepsPanel({ convId, refreshKey }) {
  const [steps, setSteps] = useState([])
  const [open, setOpen] = useState({})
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
          <span>
            <span className={'step-text' + (s.text.length > 140 && !open[s.idx] ? ' clamp' : '')}>{s.text}</span>
            {s.text.length > 140 && (
              <button type="button" className="step-more" onClick={(e) => { e.preventDefault(); setOpen({ ...open, [s.idx]: !open[s.idx] }) }}>
                {open[s.idx] ? 'Свернуть' : 'Показать полностью'}</button>
            )}
            {s.done && <span className="muted small"> — {s.done_by || 'механик'}, {fmt(s.done_at)}</span>}
          </span>
        </label>
      ))}
    </section>
  )
}
