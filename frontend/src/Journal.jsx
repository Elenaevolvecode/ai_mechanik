import { useEffect, useRef, useState } from 'react'
import { canListen, listen } from './voice.js'
import { api, getMechanic } from './api.js'

const fmt = (iso) => (iso ? new Date(iso).toLocaleString('ru-RU', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '')
const DECISION = { repair: '🔴 ремонт', recheck: '🟡 передиагностика', mismatch: '🟡 вероятная ошибка данных', normal: '🟢 норма', failed: '⚪ сбой записи' }

// Журнал ремонта по машине: одна запись на проверку; внутри — все механики, кто что делал; продолжить с того же места
const ACT = { question: '💬 спросил', step_ok: '✅ в норме:', step_fail: '❌ не в норме:', step_undo: '↩️ снял отметку', ticket: '📝', support: '📨' }
export default function Journal({ vehicleId, onResume }) {
  const [j, setJ] = useState(null)
  useEffect(() => { api.journal(vehicleId).then(setJ).catch(() => setJ({ sessions: [] })) }, [vehicleId])
  if (!j) return <div className="muted">Загрузка журнала…</div>
  if (!j.sessions.length) return <div className="journal muted">📒 Журнал ремонта пуст — по этой машине ещё не работали.</div>
  return (
    <section className="journal card-box">
      <h3>📒 Журнал ремонта</h3>
      {j.sessions.map((e) => {
        const done = e.steps.filter((s) => s.result).length
        const bad = e.steps.filter((s) => s.result === 'fail').length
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
            {e.summary ? <RepairSummary s={e.summary} />
              : e.steps.length > 0 && <div className="small">Осмотр: проверено {done} из {e.steps.length}{bad ? `, не в норме ${bad}` : ''}</div>}
            <details className="journal-events">
              <summary>Кто что делал ({e.activity.length})</summary>
              <ul>{e.activity.map((x, i) => (
                <li key={i}>{fmt(x.ts)} · <b>{x.who || 'механик'}</b> {ACT[x.kind] || ''} {x.kind === 'question' ? `«${x.text}»` : x.text}</li>
              ))}</ul>
            </details>
            {e.resume_id && (e.summary?.complete && e.summary?.tickets?.length
              ? <div className="repair-done">
                  ✅ <b>Ремонт оформлен: {e.summary.tickets.join(', ')}</b> · ждёт повторной диагностики
                  <button className="step-more" onClick={() => onResume(e.resume_id, { history: true })}>Открыть историю</button>
                </div>
              : <button className="resume-btn" onClick={() => onResume(e.resume_id)}>▶ Продолжить с этого места</button>)}
          </div>
        )
      })}
    </section>
  )
}

// название шага без цитат, ссылок и разметки (как short_title на сервере)
const shortTitle = (t) => (t || '').replace(/\*+|__/g, '').replace(/«[^»]*»/g, '').replace(/\([^()]*стр\.[^()]*\)/g, '')
  .split(':')[0].split(';')[0].replace(/\s{2,}/g, ' ').replace(/^[\s.,;—-]+|[\s.,;—-]+$/g, '').slice(0, 120) || (t || '').slice(0, 80)

// Сводка ремонта: что проверено, что не в норме, заявки, следующий шаг или «осмотр завершён»
export function RepairSummary({ s, onCreateTicket, busy }) {
  return (
    <div className={'repair-summary' + (s.complete ? ' done' : '')}>
      <div><b>Проверено {s.checked} из {s.total}</b>
        {s.fails.length > 0 && <> · не в норме {s.fails.length} → {s.tickets.length ? `заявка ${s.tickets.join(', ')}` : 'заявка не оформлена'}</>}
        {!s.fails.length && s.tickets.length > 0 && <> · заявка {s.tickets.join(', ')}</>}</div>
      {s.next && <div>➡️ <b>Следующий шаг:</b> {s.next.idx + 1}. {s.next.title}</div>}
      {s.complete && <div>🏁 <b>Осмотр завершён, ждёт повторной диагностики</b> — после ремонта сделайте повторную запись.</div>}
      {s.ticket_offer && onCreateTicket && (
        <button className="ticket-btn" disabled={busy} onClick={onCreateTicket}>
          📝 Создать заявку{s.fails.length ? ` (не в норме: ${s.fails.map((f) => 'шаг ' + (f.idx + 1)).join(', ')})` : ' на дефектовку узла'}</button>
      )}
    </div>
  )
}

const RES = { ok: { icon: '✅', title: 'В норме' }, fail: { icon: '❌', title: 'Не в норме' } }

// Ход ремонта: каждый шаг — заголовок и подпункты; результат осмотра «В норме» / «Не в норме» + комментарий (можно голосом).
// Результат сохраняется в журнал и сразу уходит агенту: «не в норме» → предложит заявку по этому шагу, «в норме» → следующая причина.
export function StepsPanel({ convId, refreshKey, lang, busy, onTurnStart, onTurn, panelRef, onSummary, onLoaded, onCreateTicket }) {
  const level = getMechanic()?.level === 'novice' ? 'novice' : 'expert'   // новичок — строго по порядку
  const [steps, setSteps] = useState([])
  const [open, setOpen] = useState({})
  const [edit, setEdit] = useState(null)       // idx шага, для которого выбираем результат
  const [comment, setComment] = useState('')
  const [listening, setListening] = useState(false)
  const stopRef = useRef(null)
  const [summary, setSummary] = useState(null)
  useEffect(() => {
    api.steps(convId).then((st) => { setSteps(st); onLoaded?.(st.length) }).catch(() => setSteps([]))
    api.summary(convId).then(setSummary).catch(() => setSummary(null))
  }, [convId, refreshKey])
  useEffect(() => { onSummary?.(summary) }, [summary])
  if (!steps.length) return null
  const firstOpen = steps.find((x) => !x.result)?.idx      // следующий по порядку непроверенный шаг
  const blockedBy = (s) => (level === 'novice' && !s.result && firstOpen != null && s.idx > firstOpen ? firstOpen : null)
  const startEdit = (s) => {
    const skipped = steps.filter((x) => x.idx < s.idx && !x.result)
    if (!s.result && skipped.length && level === 'expert' &&
        !window.confirm(`Шаг ${skipped.map((x) => x.idx + 1).join(', ')} не проверен — всё равно отметить шаг ${s.idx + 1}?`)) return
    setEdit(s.idx); setComment(s.comment || '')
  }

  const send = async (s, result) => {
    stopRef.current?.()
    const text = comment.trim()
    setEdit(null); setComment('')
    onTurnStart?.(`📋 Шаг ${s.idx + 1} «${shortTitle(s.title)}»: ${result === 'ok' ? 'в норме' : 'не в норме'}${text ? ' — ' + text : ''}`)
    try {
      const r = await api.stepResult(convId, s.idx, result, text, lang)
      setSteps(r.steps)
      if (r.summary) setSummary(r.summary)
      onTurn?.(r)
    } catch (e) { onTurn?.({ error: e.message }) }
  }
  const mic = () => {
    if (!canListen) { alert('Голосовой ввод не поддерживается этим браузером'); return }
    if (listening) { stopRef.current?.(); return }
    setListening(true)
    stopRef.current = listen(lang, {
      onInterim: (t) => setComment(t), onFinal: (t) => setComment(t),
      onEnd: () => setListening(false), onError: () => setListening(false),
    })
  }
  return (
    <section className="steps card-box" ref={panelRef}>
      <h4>📒 Ход ремонта</h4>
      <div className="muted small">{level === 'novice' ? 'Режим «Новичок»: шаги по порядку — следующий откроется после отметки предыдущего.'
        : 'Режим «Опытный»: можно в любом порядке, следующий по порядку шаг подсвечен.'}</div>
      {summary && <RepairSummary s={summary} onCreateTicket={onCreateTicket} busy={busy} />}
      {steps.map((s) => {
        const long = (s.title + s.items.join(' ')).length > 160
        return (
          <div key={s.idx} className={'step' + (s.result ? ' ' + s.result : '') + (s.idx === firstOpen ? ' next' : '') + (blockedBy(s) != null ? ' locked' : '')}>
            <div className={long && !open[s.idx] ? 'step-body clamp' : 'step-body'}>
              <div className="step-title">{s.idx + 1}. {s.title}</div>
              {s.items.length > 0 && <ul className="step-items">{s.items.map((it, j) => <li key={j}>{it}</li>)}</ul>}
            </div>
            {long && (
              <button type="button" className="step-more" onClick={() => setOpen({ ...open, [s.idx]: !open[s.idx] })}>
                {open[s.idx] ? 'Свернуть' : 'Показать полностью'}</button>
            )}
            {s.result && edit !== s.idx && (
              <div className="step-result">
                {RES[s.result].icon} <b>{RES[s.result].title}</b>{s.comment ? ` — ${s.comment}` : ''}
                <span className="muted small"> · {s.done_by || 'механик'}, {fmt(s.done_at)}</span>
                <button type="button" className="step-more inline" disabled={busy} onClick={() => startEdit(s)}>Изменить</button>
              </div>
            )}
            {!s.result && edit !== s.idx && (
              blockedBy(s) != null
                ? <button type="button" className="step-check" disabled>🔒 Сначала шаг {blockedBy(s) + 1}</button>
                : <button type="button" className="step-check" disabled={busy} onClick={() => startEdit(s)}>
                    {s.idx === firstOpen ? '➡️ ' : ''}Отметить результат осмотра</button>
            )}
            {edit === s.idx && (
              <div className="step-form">
                <div className="step-comment">
                  <input value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Комментарий (необязательно): что увидели" />
                  <button type="button" className={'mic' + (listening ? ' on' : '')} onClick={mic} aria-label="Комментарий голосом">{listening ? '⏺' : '🎤'}</button>
                </div>
                <div className="step-buttons">
                  <button type="button" className="res-ok" disabled={busy} onClick={() => send(s, 'ok')}>✅ В норме</button>
                  <button type="button" className="res-fail" disabled={busy} onClick={() => send(s, 'fail')}>❌ Не в норме</button>
                </div>
                <button type="button" className="step-more" onClick={() => { stopRef.current?.(); setEdit(null) }}>Отмена</button>
              </div>
            )}
          </div>
        )
      })}
    </section>
  )
}
