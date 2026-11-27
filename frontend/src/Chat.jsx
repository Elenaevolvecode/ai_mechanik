import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { api } from './api.js'
import VerdictCard, { StatusStrip } from './VerdictCard.jsx'
import PageViewer from './PageViewer.jsx'
import RefusalCard from './RefusalCard.jsx'
import { useBack } from './backStack.js'
import { canListen, canSpeak, listen, speak, stopSpeaking } from './voice.js'
import DraftCard from './DraftCard.jsx'
import { StepsPanel } from './Journal.jsx'

const QUICK = ['Можно ли своим ходом перегнать машину на базу?', 'Почему это опасно?']

export default function Chat({ conv, config, lang }) {
  const [messages, setMessages] = useState(conv.messages || [])
  const [diagnosis, setDiagnosis] = useState(conv.diagnosis || null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(null) // {manualId, page, title}
  const [listening, setListening] = useState(false)
  const [speaking, setSpeaking] = useState(null)
  const [showRu, setShowRu] = useState({})
  const [stepsKey, setStepsKey] = useState(0)  // обновить сводку ремонта после заявки
  const stopRef = useRef(null)
  const [fromVoice, setFromVoice] = useState(false)
  useBack(Boolean(page), () => setPage(null))
  const bottom = useRef(null)
  const started = useRef(false)

  useEffect(() => {
    if (conv.firstMessage && !started.current) {
      started.current = true
      send(conv.firstMessage)
    }
  }, [])

  const stepsRef = useRef(null)
  const skipAutoScroll = useRef(Boolean(conv.resumed))  // «Продолжить»: не прокручивать к последнему сообщению
  const resumedScrolled = useRef(false)
  const [repair, setRepair] = useState(null)   // сводка ремонта: проверено X из N
  const scrollToSteps = () => setTimeout(() => stepsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 120)

  const lastRef = useRef(null)
  useEffect(() => {
    if (skipAutoScroll.current) { skipAutoScroll.current = false; return }
    // новый ответ агента показываем с начала (шапка карточки), остальное — прокрутка вниз
    const last = messages[messages.length - 1]
    if (!busy && last?.role === 'assistant' && lastRef.current) {
      lastRef.current.scrollIntoView({ behavior: 'smooth', block: 'start' })
    } else {
      bottom.current?.scrollIntoView({ behavior: 'smooth' })
    }
  }, [messages, busy])

  const send = async (t) => {
    const msg = (t ?? text).trim()
    if (!msg || busy) return
    setText('')
    setMessages((m) => [...m, { role: 'user', text: msg }])
    setBusy(true)
    try {
      const r = await api.send(conv.conversation_id, msg, lang, fromVoice && t === undefined)
      setFromVoice(false)
      setMessages((m) => [...m, r.message])
      if (r.message.diagnosis) setDiagnosis(r.message.diagnosis)
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `⚠️ ${e.message}` }])
    }
    setBusy(false)
  }

  const mic = () => {
    if (!canListen) {
      alert('Голосовой ввод не поддерживается этим браузером. Нужен Chrome (Android) или Safari (iPhone) и адрес https://')
      return
    }
    if (listening) { stopRef.current?.(); return }
    stopSpeaking()
    setListening(true)
    stopRef.current = listen(lang, {
      onInterim: (t) => setText(t),
      onFinal: (t) => { setText(t); setFromVoice(true) },  // механик может поправить текст перед отправкой
      onEnd: () => setListening(false),
      onError: (e) => {
        setListening(false)
        if (e === 'not-allowed') alert('Разрешите доступ к микрофону в настройках браузера')
        else if (e === 'language-not-supported') alert('Этот язык не поддерживается распознаванием речи в вашем браузере')
      },
    })
  }

  const say = (i, m) => {
    if (speaking === i) { stopSpeaking(); setSpeaking(null); return }
    const sec = m.card?.sections
    const text = m.card?.translation || (sec ? [sec.what, sec.risk, sec.todo].filter(Boolean).join('\n\n') || m.text : m.text)
    setSpeaking(i)
    speak(text, m.card?.translation || m.text_ru ? lang : 'ru', () => setSpeaking(null))
  }

  const ack = async () => {
    if (busy) return
    setMessages((m) => [...m, { role: 'user', text: 'Всё равно создать заявку (подтверждаю после предупреждения о низкой уверенности)' }])
    setBusy(true)
    try {
      const r = await api.ack(conv.conversation_id)
      setMessages((m) => [...m, r.message])
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `⚠️ ${e.message}` }])
    }
    setBusy(false)
  }

  const support = async (i) => {
    try {
      const r = await api.support(conv.conversation_id, i)
      setMessages((ms) => ms.map((x, j) => (j === i ? { ...x, support_request: r } : x)).concat(
        r.already_created ? [] : [{ role: 'system', text: `📨 Запрос в техподдержку ${r.number} создан — его передадут производителю двигателя` }]))
    } catch (e) { alert(e.message) }
  }

  const onTicket = (ticketId, text) => { setMessages((m) => [...m, { role: 'system', text: text || `✅ Заявка ${ticketId} создана` }]); setStepsKey((k) => k + 1) }

  const links = {
    a: ({ href, children }) => {
      const m = /^page:([\w-]+)\/(\d+)$/.exec(href || '')
      if (m) {
        return (
          <button className="ref" onClick={() => setPage({ manualId: m[1], page: Number(m[2]), title: String(children) })}>
            📄 {children}
          </button>
        )
      }
      return <a href={href} target="_blank" rel="noreferrer">{children}</a>
    },
  }

  const lastDiagIdx = messages.map((m) => Boolean(m.diagnosis)).lastIndexOf(true)
  const decision = diagnosis?.assessment?.decision
  const quick = QUICK

  return (
    <main className="chat">
      <div className="chat-head">
        <b>{conv.vehicle.vehicle_id}</b> · {conv.vehicle.make} {conv.vehicle.model || ''} · {conv.vehicle.engine_model}
        <span className="muted"> · {conv.session_id}</span>
      </div>
      {diagnosis && <StatusStrip diagnosis={diagnosis} />}

      <div className="messages">
        {messages.map((m, i) => (
          <div key={i} ref={i === messages.length - 1 ? lastRef : null} className={'msg ' + m.role}>
            {m.role === 'assistant' ? (
              <>
                {m.diagnosis ? (
                  <VerdictCard card={m.card} diagnosis={m.diagnosis} links={links} onOpenPage={setPage} onAck={ack} busy={busy} config={config} />
                ) : (
                  <ReactMarkdown urlTransform={(u) => u} components={links}>{showRu[i] && m.text_ru ? m.text_ru : m.text}</ReactMarkdown>
                )}
                <div className="msg-actions">
                  {canSpeak && <button onClick={() => say(i, m)}>{speaking === i ? '⏹ Стоп' : '🔊 Прочитать'}</button>}
                  {m.text_ru && !m.diagnosis && (
                    <button onClick={() => setShowRu({ ...showRu, [i]: !showRu[i] })}>{showRu[i] ? '🌐 Перевод' : '🇷🇺 Оригинал по-русски'}</button>
                  )}
                </div>
                {m.diagnosis && i === lastDiagIdx && (
                  <StepsPanel convId={conv.conversation_id} refreshKey={`${i}-${stepsKey}`} lang={lang} busy={busy}
                    panelRef={stepsRef} onSummary={setRepair} onCreateTicket={() => send('Создай заявку')}
                    onLoaded={(n) => { if (n && conv.resumed && !resumedScrolled.current) { resumedScrolled.current = true; scrollToSteps() } }}
                    onTurnStart={(t) => { setMessages((ms) => [...ms, { role: 'user', text: t }]); setBusy(true) }}
                    onTurn={(r) => {
                      setBusy(false)
                      setMessages((ms) => [...ms, r.error ? { role: 'assistant', text: `⚠️ ${r.error}` } : r.message])
                      // остаёмся на ответе агента; вернуться к «Ходу ремонта» — кнопкой под ответом или внизу
                    }} />
                )}
                {m.contradiction && (
                  m.support_request
                    ? <div className="support-done">📨 Запрос в техподдержку <b>{m.support_request.number}</b> создан</div>
                    : <button className="support-btn" disabled={busy} onClick={() => support(i)}>📨 Запрос в техподдержку</button>
                )}
                {m.step_result && (m.next_step
                  ? <button className="back-steps next" onClick={scrollToSteps}>➡️ Следующий шаг {m.next_step.idx + 1}: {m.next_step.title}</button>
                  : <button className="back-steps" onClick={scrollToSteps}>📒 К ходу ремонта{repair && repair.total ? ` (${repair.checked}/${repair.total})` : ''}</button>
                )}
                {m.offer_ticket && i === messages.length - 1 && !busy && (
                  <button className="ticket-btn" onClick={() => send('Создай заявку')}>📝 Создать заявку</button>
                )}
                {m.ticket_refusal && <RefusalCard refusal={m.ticket_refusal} />}
                {m.drafts?.map((d) => (
                  <DraftCard key={d.draft_id} draft={d} onTicket={onTicket} onOpenPage={setPage} config={config} />
                ))}
                {m.tools?.length > 0 && (
                  <details className="tools">
                    <summary>Что сделал агент ({m.tools.length})</summary>
                    <ul>
                      {m.tools.map((t, j) => (
                        <li key={j}><code>{t.name}</code>{t.args?.query ? ` «${t.args.query}»` : ''} — {t.summary}</li>
                      ))}
                    </ul>
                  </details>
                )}
              </>
            ) : (
              m.text
            )}
          </div>
        ))}
        {busy && <div className="msg assistant typing">Агент думает…</div>}
        <div ref={bottom} />
      </div>

      <div className="composer">
        {repair && repair.total > 0 && !repair.complete && (
          <button className="steps-fab" onClick={scrollToSteps}>📒 Ход ремонта {repair.checked}/{repair.total}</button>
        )}
        {decision && decision !== 'failed' && (
          <div className="quick">
            {quick.map((q) => (
              <button key={q} disabled={busy} onClick={() => send(q)}>{q}</button>
            ))}
          </div>
        )}
        {!diagnosis && !busy && (
          <button className="big-btn" onClick={() => send('Получить результат диагностики')}>Получить результат диагностики</button>
        )}
        <form className="input-row" onSubmit={(e) => { e.preventDefault(); send() }}>
          <button type="button" className={'mic' + (listening ? ' on' : '')} onClick={mic} disabled={busy}
            aria-label="Голосовой ввод">{listening ? '⏺' : '🎤'}</button>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={listening ? 'Говорите…' : 'Вопрос механика…'} disabled={busy} />
          <button type="submit" disabled={busy || !text.trim()}>➤</button>
        </form>
      </div>

      {page && <PageViewer page={page} onClose={() => setPage(null)} />}
    </main>
  )
}
