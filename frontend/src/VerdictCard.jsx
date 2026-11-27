import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import TrendChart from './TrendChart.jsx'

export const DECISION = {
  normal: { cls: 'ok', icon: '🟢', short: 'Норма' },
  repair: { cls: 'bad', icon: '🔴', short: 'Нужен ремонт' },
  recheck: { cls: 'warn', icon: '🟡', short: 'Повторить диагностику' },
  mismatch: { cls: 'warn', icon: '🟠', short: 'Вероятная ошибка данных' },
  failed: { cls: 'gray', icon: '⚪', short: 'Повторить запись' },
}
const URG = { high: 'высокий', medium: 'средний', low: 'низкий' }
const QUALITY = { good: 'хорошая', warning: 'с помехами', bad: 'плохая' }
const pagesWord = (n) => `${n} ${n % 10 === 1 && n % 100 !== 11 ? 'страница' : [2, 3, 4].includes(n % 10) && ![12, 13, 14].includes(n % 100) ? 'страницы' : 'страниц'}`
const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`)

const BLOCKS = [
  ['what', '🔎', 'Что случилось'],
  ['risk', '⚠️', 'Чем грозит'],
  ['todo', '🛠', 'Что сделать'],
]

export default function VerdictCard({ card, diagnosis, links, onOpenPage, onAck, busy, config, onTicket }) {
  const { result: d, assessment: a } = diagnosis
  const s = DECISION[a.decision] || DECISION.failed
  const sec = card?.sections || {}
  const md = (text) => <ReactMarkdown urlTransform={(u) => u} components={links}>{text}</ReactMarkdown>

  return (
    <div className={'verdict ' + s.cls}>
      <div className="verdict-head">
        <div className="verdict-title">{s.icon} {a.title}</div>
        {d.anomaly_type && <div className="verdict-type">{d.anomaly_type} · {d.anomaly_title}</div>}
        {d.status !== 'check_failed' && (
          <div className="verdict-nums">
            <span>Отклонение <b>{pct(d.anomaly_score)}</b></span>
            <span>Уверенность <b>{pct(d.confidence)}</b></span>
            <span>Запись <b>{QUALITY[d.signal_quality]}</b></span>
          </div>
        )}
        {a.urgency && a.decision === 'repair' && (
          <div className="verdict-urg">Приоритет: <b className={'urg ' + a.urgency}>{URG[a.urgency]}</b> — {a.urgency_meaning}
            <div className="muted small">{a.urgency_basis}</div></div>
        )}
        {a.recheck_timing && (
          <div className="verdict-urg"><b>Рекомендуем повторную диагностику {a.recheck_timing === 'before_trip' ? 'до выпуска в рейс' : 'на следующем заезде'}</b></div>
        )}
        {(a.decision === 'recheck' || a.decision === 'repair') && a.thresholds && (
          <div className="muted small">Пороги уверенности: ниже {a.thresholds.warning} — предупреждение и повторная диагностика,
            ниже {a.thresholds.no_ticket} — заявка не создаётся.</div>
        )}
      </div>

      <div className="verdict-body">
        {d.security_warning && <div className="security-warn" role="alert">🛡️ {d.security_warning}</div>}
        {card?.translation && (
          <section className="vblock translation"><h4>🌐 Перевод</h4>{md(card.translation)}</section>
        )}
        {card?.intro && <div className="vblock intro">{md(card.intro)}</div>}
        {BLOCKS.map(([k, icon, title]) => sec[k] && (
          <section key={k} className={'vblock ' + k}>
            <h4>{icon} {title}</h4>
            {k === 'todo' ? <Steps text={sec[k]} md={md} /> : md(sec[k])}
          </section>
        ))}
        {card?.cites?.length > 0 && (
          <details className="vblock where">
            <summary><h4>📄 Где в руководстве — {pagesWord(card.cites.length)}</h4></summary>
            <div className="cites">
              {card.cites.map((c) => (
                <button key={c.manual_id + c.pdf_page} className="ref big"
                  onClick={() => onOpenPage({ manualId: c.manual_id, page: c.pdf_page, title: c.label })}>
                  {c.label}
                </button>
              ))}
            </div>
          </details>
        )}
        <TrendChart vehicleId={d.vehicle_id} sessionId={d.session_id} />
        {sec.parts && (
          <section className="vblock parts"><h4>🔩 Запчасти</h4>{md(sec.parts)}</section>
        )}
        {sec.conclusion && (
          <section className="vblock"><h4>💡 Вывод</h4>{md(sec.conclusion)}</section>
        )}
        {(sec.repair || sec.limits) && (
          <details className="vmore">
            <summary>Возможный ремонт и ограничения</summary>
            {sec.repair && <><h4>Возможный ремонт</h4>{md(sec.repair)}</>}
            {sec.limits && <><h4>Ограничения</h4>{md(sec.limits)}</>}
          </details>
        )}
        {a.ticket_policy === 'after_ack' && onAck && (
          <div className="ack-box">
            <div>⚠️ Уверенность модели низкая. Рекомендуем сначала повторную диагностику. Если вы всё же уверены, что нужна дефектовка:</div>
            <button className="ack-btn" disabled={busy} onClick={onAck}>Всё равно создать заявку</button>
            {a.urgency && <div className="muted small">Приоритет заявки будет: {URG[a.urgency]} — {a.urgency_meaning}</div>}
          </div>
        )}
        <details className="vmore">
          <summary>На чём основан вывод</summary>
          <ul>{a.basis.map((b, i) => <li key={i}>{b}</li>)}</ul>
          {d.description && <div className="muted">Признаки от модели: {d.description}</div>}
          <div className="muted">Модель {d.model_version}, проверка {d.session_id}</div>
        </details>
      </div>
    </div>
  )
}

// Первые 3 шага сразу, остальные — по кнопке (вердикт читается за 10 секунд)
function Steps({ text, md }) {
  const [all, setAll] = useState(false)
  const parts = text.split(/\n(?=\s*\d+[.)]\s)/)
  if (parts.length <= 4) return md(text)
  const isIntro = !/^\s*\d+[.)]\s/.test(parts[0])
  const shown = isIntro ? 4 : 3
  const visible = parts.slice(0, shown).join('\n')
  const rest = parts.length - shown
  return (
    <>
      {md(all ? text : visible)}
      {!all && rest > 0 && <button className="more-btn" onClick={() => setAll(true)}>Ещё {rest} {rest === 1 ? 'шаг' : rest < 5 ? 'шага' : 'шагов'} ▾</button>}
    </>
  )
}

export function StatusStrip({ diagnosis }) {
  const { result: d, assessment: a } = diagnosis
  const s = DECISION[a.decision] || DECISION.failed
  return (
    <div className={'strip ' + s.cls}>
      {s.icon} <b>{s.short}</b>
      {d.anomaly_type && <span> · {d.anomaly_type} {d.anomaly_title}</span>}
      {a.urgency && a.decision === 'repair' && <span> · приоритет {URG[a.urgency]}</span>}
    </div>
  )
}
