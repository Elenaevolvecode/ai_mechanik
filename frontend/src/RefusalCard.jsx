import { useState } from 'react'

// Заявку оформить нельзя: причина и текст рекомендации на дефектовку, который можно скопировать
export default function RefusalCard({ refusal }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(refusal.text)
    } catch {
      const ta = document.createElement('textarea')
      ta.value = refusal.text; document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove()
    }
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <div className="refusal">
      <div className="draft-title">🚫 Заявка не оформлена</div>
      <ul>{refusal.reasons.map((r, i) => <li key={i}>{r}</li>)}</ul>
      <div className="muted small">Текст рекомендации на дефектовку — можно скопировать и передать мастеру:</div>
      <pre className="rec-text">{refusal.text}</pre>
      <button className="big-btn" onClick={copy}>{copied ? '✅ Скопировано' : '📋 Скопировать'}</button>
    </div>
  )
}
