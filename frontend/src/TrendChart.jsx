import { useEffect, useState } from 'react'

// B2: динамика anomaly_score по проверкам машины (до текущей включительно). Одна серия — легенда не нужна.
const ICON = { normal: '🟢', repair: '🔴', recheck: '🟡', not_applicable: '🟠', failed: '⚪' }
const TREND = { 'рост': '📈 Отклонение растёт', 'снижение': '📉 Отклонение снижается', 'стабильно': '➡️ Без изменений', 'нет данных': 'ℹ️ Мало данных' }
const W = 320, H = 150, PL = 30, PR = 26, PT = 18, PB = 40

const fmt = (iso) => new Date(iso).toLocaleDateString('ru-RU', { day: '2-digit', month: '2-digit' })

export default function TrendChart({ vehicleId, sessionId }) {
  const [h, setH] = useState(null)
  const [sel, setSel] = useState(null)
  useEffect(() => {
    fetch(`/api/vehicles/${vehicleId}/history?session_id=${encodeURIComponent(sessionId)}`)
      .then((r) => (r.ok ? r.json() : null)).then(setH).catch(() => setH(null))
  }, [vehicleId, sessionId])
  if (!h || !h.checks?.length) return null

  const n = h.checks.length
  const x = (i) => PL + (n === 1 ? (W - PL - PR) / 2 : (i * (W - PL - PR)) / (n - 1))
  const y = (v) => PT + (1 - v) * (H - PT - PB)
  // линия рвётся на сбоях записи (у них нет балла)
  const segs = []
  let cur = []
  h.checks.forEach((c, i) => {
    if (c.anomaly_score == null) { if (cur.length) segs.push(cur); cur = [] } else cur.push([x(i), y(c.anomaly_score)])
  })
  if (cur.length) segs.push(cur)
  const s = sel != null ? h.checks[sel] : null

  return (
    <section className="vblock trend">
      <h4>📈 Динамика по проверкам</h4>
      <div className={'trend-label ' + (h.trend === 'рост' ? 'up' : '')}>{TREND[h.trend] || h.trend}</div>
      <svg viewBox={`0 0 ${W} ${H}`} className="trend-svg" role="img"
        aria-label={`anomaly_score по проверкам: ${h.checks.map((c) => `${fmt(c.checked_at)} ${c.anomaly_score ?? 'сбой'}`).join(', ')}`}>
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <line x1={PL} x2={W - PR} y1={y(v)} y2={y(v)} className="grid" />
            <text x={PL - 6} y={y(v) + 4} className="axis" textAnchor="end">{v}</text>
          </g>
        ))}
        <line x1={PL} x2={W - PR} y1={y(0.8)} y2={y(0.8)} className="ref-line" />
        <text x={PL + 4} y={y(0.8) - 4} className="axis">0.8 — высокий приоритет</text>
        {segs.map((pts, k) => pts.length > 1 && (
          <polyline key={k} points={pts.map((p) => p.join(',')).join(' ')} className="series" />
        ))}
        {h.checks.map((c, i) => {
          const failed = c.anomaly_score == null
          const cy = failed ? y(0) : y(c.anomaly_score)
          return (
            <g key={c.session_id} onClick={() => setSel(i === sel ? null : i)} className="pt">
              <circle cx={x(i)} cy={cy} r="16" className="hit" />
              <circle cx={x(i)} cy={cy} r={c.current ? 6 : 4.5} className={failed ? 'mark failed' : 'mark' + (c.current ? ' cur' : '')} />
              {c.current && !failed && (
                <text x={x(i)} y={cy - 11} textAnchor="middle" className="val">{c.anomaly_score.toFixed(2)}</text>
              )}
              {failed && <text x={x(i)} y={cy - 9} textAnchor="middle" className="axis">сбой</text>}
              <text x={x(i)} y={H - PB + 16} textAnchor="middle" className="axis">{ICON[c.decision]}</text>
              <text x={x(i)} y={H - PB + 31} textAnchor="middle" className={'axis' + (c.current ? ' strong' : '')}>{fmt(c.checked_at)}</text>
            </g>
          )
        })}
      </svg>
      {s ? (
        <div className="trend-tip">
          {fmt(s.checked_at)} · {s.session_id}: <b>{s.decision_title}</b>
          {s.anomaly_type && <> · {s.anomaly_type} {s.anomaly_title}</>}
          {s.anomaly_score != null && <> · балл {s.anomaly_score.toFixed(2)}, уверенность {Math.round(s.confidence * 100)}%</>}
        </div>
      ) : (
        <div className="muted trend-hint">Нажмите на точку, чтобы увидеть проверку</div>
      )}
      <p className="trend-summary">{h.summary}</p>
      <details className="vmore">
        <summary>Таблица проверок</summary>
        <table className="trend-table">
          <thead><tr><th>Дата</th><th>Итог</th><th>Тип</th><th>Балл</th></tr></thead>
          <tbody>
            {h.checks.map((c) => (
              <tr key={c.session_id} className={c.current ? 'cur' : ''}>
                <td>{fmt(c.checked_at)}</td><td>{ICON[c.decision]} {c.decision_title.split(':')[0]}</td>
                <td>{c.anomaly_type || '—'}</td><td>{c.anomaly_score != null ? c.anomaly_score.toFixed(2) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  )
}
