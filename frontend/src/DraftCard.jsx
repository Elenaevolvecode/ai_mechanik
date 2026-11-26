import { useState } from 'react'
import { api } from './api.js'

const URG = { high: 'высокий', medium: 'средний', low: 'низкий' }

export default function DraftCard({ draft, onTicket, onOpenPage, config }) {
  const [status, setStatus] = useState(draft.status || 'pending')
  const [ticket, setTicket] = useState(draft.ticket_id || null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const p = draft.payload
  const manualId = (name) => config?.manuals?.find((m) => m.designation === name)?.id

  const confirm = async () => {
    setBusy(true); setErr('')
    try {
      const r = await api.confirm(draft.draft_id)
      setTicket(r.ticket_id); setStatus('sent'); onTicket?.(r.ticket_id)
    } catch (e) { setErr(e.message) }
    setBusy(false)
  }
  const cancel = async () => { await api.cancel(draft.draft_id).catch(() => {}); setStatus('cancelled') }

  return (
    <div className={'draft ' + status}>
      <div className="draft-title">📝 Черновик заявки на дефектовку</div>
      <dl>
        <dt>Машина / проверка</dt><dd>{p.vehicle_id} / {p.session_id}</dd>
        <dt>Тип отклонения</dt><dd>{p.anomaly_type}</dd>
        <dt>Диагноз</dt><dd>{p.conclusion}</dd>
        <dt>Приоритет</dt><dd><b>{URG[p.urgency]}</b>{draft.urgency_meaning ? ` — ${draft.urgency_meaning}` : ''}
          {draft.urgency_basis && <div className="muted small">{draft.urgency_basis}</div>}</dd>
        {draft.low_confidence_ack && <><dt>Внимание</dt><dd>⚠️ Уверенность модели низкая — заявка создана по решению механика после предупреждения</dd></>}
        <dt>Работы</dt><dd><ol>{p.operations.map((o, i) => <li key={i}>{o}</li>)}</ol></dd>
        <dt>Запчасти</dt><dd>{p.spare_parts.length ? <ul>{p.spare_parts.map((o, i) => <li key={i}>{o}</li>)}</ul> : '—'}</dd>
        {draft.dropped_references?.length > 0 && <><dt>Не включены как доказательство</dt><dd className="muted small">{draft.dropped_references.join('; ')}</dd></>}
        <dt>Источники</dt>
        <dd>
          {p.references.map((r, i) => (
            <button key={i} className="ref" onClick={() => manualId(r.manual) && onOpenPage({ manualId: manualId(r.manual), page: r.pdf_page, title: `${r.manual}, стр. ${r.pdf_page}` })}>
              📄 {r.manual}, стр. {r.pdf_page}
            </button>
          ))}
        </dd>
      </dl>
      {status === 'pending' && (
        <div className="draft-actions">
          <button className="big-btn" disabled={busy} onClick={confirm}>{busy ? 'Отправка…' : 'Подтвердить и отправить'}</button>
          <button className="link-btn" disabled={busy} onClick={cancel}>Отменить</button>
        </div>
      )}
      {status === 'sent' && <div className="draft-done">✅ Заявка <b>{ticket}</b> создана в ТОиР</div>}
      {status === 'cancelled' && <div className="muted">Черновик отменён</div>}
      {err && <div className="alert">{err}</div>}
    </div>
  )
}
