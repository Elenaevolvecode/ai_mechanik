import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import { api, pageUrl } from './api.js'
import StatusBanner from './StatusBanner.jsx'
import DraftCard from './DraftCard.jsx'

const QUICK = ['Можно ли своим ходом перегнать машину на базу?', 'Почему это опасно?', 'Создать заявку']

export default function Chat({ conv, config }) {
  const [messages, setMessages] = useState(conv.messages || [])
  const [diagnosis, setDiagnosis] = useState(conv.diagnosis || null)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(null) // {manualId, page, title}
  const bottom = useRef(null)
  const started = useRef(false)

  useEffect(() => {
    if (conv.firstMessage && !started.current) {
      started.current = true
      send(conv.firstMessage)
    }
  }, [])

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, busy])

  const send = async (t) => {
    const msg = (t ?? text).trim()
    if (!msg || busy) return
    setText('')
    setMessages((m) => [...m, { role: 'user', text: msg }])
    setBusy(true)
    try {
      const r = await api.send(conv.conversation_id, msg)
      setMessages((m) => [...m, r.message])
      if (r.message.diagnosis) setDiagnosis(r.message.diagnosis)
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', text: `⚠️ ${e.message}` }])
    }
    setBusy(false)
  }

  const onTicket = (ticketId) => setMessages((m) => [...m, { role: 'system', text: `✅ Заявка ${ticketId} создана` }])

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

  const decision = diagnosis?.assessment?.decision
  const quick = decision === 'repair' ? QUICK : QUICK.slice(0, 2)

  return (
    <main className="chat">
      <div className="chat-head">
        <b>{conv.vehicle.vehicle_id}</b> · {conv.vehicle.make} {conv.vehicle.model || ''} · {conv.vehicle.engine_model}
        <span className="muted"> · {conv.session_id}</span>
      </div>
      {diagnosis && <StatusBanner diagnosis={diagnosis} config={config} />}

      <div className="messages">
        {messages.map((m, i) => (
          <div key={i} className={'msg ' + m.role}>
            {m.role === 'assistant' ? (
              <>
                <ReactMarkdown urlTransform={(u) => u} components={links}>{m.text}</ReactMarkdown>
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
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Вопрос механика…" disabled={busy} />
          <button type="submit" disabled={busy || !text.trim()}>➤</button>
        </form>
      </div>

      {page && (
        <div className="modal" onClick={() => setPage(null)}>
          <div className="modal-body" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <span>{page.title}</span>
              <button className="link-btn" onClick={() => setPage(null)}>✕ Закрыть</button>
            </div>
            <img src={pageUrl(page.manualId, page.page)} alt={page.title} />
          </div>
        </div>
      )}
    </main>
  )
}
