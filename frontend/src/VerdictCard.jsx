import { useState } from 'react'
import ReactMarkdown from 'react-markdown'
import TrendChart from './TrendChart.jsx'

export const DECISION = {
  normal: { cls: 'ok', icon: '🟢', short: 'Норма' },
  repair: { cls: 'bad', icon: '🔴', short: 'Нужен ремонт' },
  recheck: { cls: 'warn', icon: '🟡', short: 'Повторить диагностику' },
  not_applicable: { cls: 'warn', icon: '🟠', short: 'Нужна дефектовка' },
  failed: { cls: 'gray', icon: '⚪', short: 'Повторить запись' },
}
const URG = { high: 'высокий', medium: 'средний', low: 'низкий' }
const QUALITY = { good: 'хорошая', warning: 'с помехами', bad: 'плохая' }
const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`)

const BLOCKS = [
  ['what', '🔎', 'Что случилось'],
  ['risk', '⚠️', 'Чем грозит'],
  ['todo', '🛠', 'Что сделать'],
]

export default function VerdictCard({ card, diagnosis, links, onOpenPage }) {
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
        {a.urgency && (
          <div className="verdict-urg">Приоритет: <b className={'urg ' + a.urgency}>{URG[a.urgency]}</b> — {a.urgency_basis}</div>
        )}
        {a.recheck_before_trip != null && (
          <div className="verdict-urg"><b>{a.recheck_before_trip ? '⛔ Повторная диагностика ДО выпуска в рейс' : '✅ Можно в рейс, перепроверить на следующем заезде'}</b></div>
        )}
      </div>

      <div className="verdict-body">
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
          <section className="vblock where">
            <h4>📄 Где в руководстве</h4>
            <div className="cites">
              {card.cites.map((c) => (
                <button key={c.manual_id + c.pdf_page} className="ref big"
                  onClick={() => onOpenPage({ manualId: c.manual_id, page: c.pdf_page, title: c.label })}>
                  {c.label}
                </button>
              ))}
            </div>
          </section>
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
      {a.urgency && <span> · приоритет {URG[a.urgency]}</span>}
    </div>
  )
}
