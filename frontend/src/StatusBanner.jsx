const STYLE = {
  normal: { cls: 'ok', icon: '🟢' },
  repair: { cls: 'bad', icon: '🔴' },
  recheck: { cls: 'warn', icon: '🟡' },
  not_applicable: { cls: 'warn', icon: '🟠' },
  failed: { cls: 'gray', icon: '⚪' },
}
const URG = { high: 'высокий', medium: 'средний', low: 'низкий' }
const pct = (x) => (x == null ? '—' : `${Math.round(x * 100)}%`)

export default function StatusBanner({ diagnosis }) {
  const { result: d, assessment: a } = diagnosis
  if (!d || !a) return null
  const s = STYLE[a.decision] || STYLE.failed
  return (
    <div className={'status ' + s.cls}>
      <div className="status-title">{s.icon} {a.title}</div>
      {d.anomaly_type && <div className="status-type">{d.anomaly_type} · {d.anomaly_title}</div>}
      {d.status !== 'check_failed' && (
        <div className="status-nums">
          <span>Отклонение: <b>{pct(d.anomaly_score)}</b></span>
          <span>Уверенность: <b>{pct(d.confidence)}</b></span>
          <span>Запись: <b>{{ good: 'хорошая', warning: 'с помехами', bad: 'плохая' }[d.signal_quality]}</b></span>
        </div>
      )}
      {a.urgency && <div className="status-urg">Приоритет заявки: <b>{URG[a.urgency]}</b> — {a.urgency_basis}</div>}
      {a.recheck_before_trip != null && (
        <div className="status-urg"><b>{a.recheck_before_trip ? 'Передиагностика до выпуска в рейс' : 'Можно в рейс, перепроверить на следующем заезде'}</b></div>
      )}
      <details>
        <summary>На чём основан вывод</summary>
        <ul>{a.basis.map((b, i) => <li key={i}>{b}</li>)}</ul>
        {d.description && <div className="muted">Признаки от модели: {d.description}</div>}
      </details>
    </div>
  )
}
