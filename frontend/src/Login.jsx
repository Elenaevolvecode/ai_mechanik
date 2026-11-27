import { useState } from 'react'
import { useBack } from './backStack.js'

export function Policy({ onClose }) {
  useBack(true, onClose)
  return (
    <main className="page policy">
      <button className="link-btn" onClick={onClose}>← Назад</button>
      <h2>Политика обработки персональных данных</h2>
      <div className="demo-badge">ДЕМО — шаблонный текст для хакатона, не юридический документ</div>
      <p><b>1. Оператор.</b> Персональные данные обрабатывает организация, эксплуатирующая сервис «Цифровой механик» (далее — Оператор).</p>
      <p><b>2. Какие данные.</b> Имя или табельный номер, время входа, время согласий, вопросы механика к агенту, созданные заявки и запросы в техподдержку, журнал действий по машинам.</p>
      <p><b>3. Цели.</b> Учёт ремонтных работ по машинам, передача ремонта между сменами, создание заявок в системе ТОиР, статистика по парку, расчёт стоимости работы сервиса.</p>
      <p><b>4. Правовое основание.</b> Согласие субъекта персональных данных (ст. 6, 9 Федерального закона № 152-ФЗ «О персональных данных»).</p>
      <p><b>5. Хранение.</b> Данные хранятся на сервере Оператора в базе данных. Голос не записывается и не хранится: распознавание речи выполняет браузер. Тексты вопросов передаются модели Yandex AI Studio для формирования ответа.</p>
      <p><b>6. Срок.</b> До достижения целей обработки или отзыва согласия.</p>
      <p><b>7. Права.</b> Вы можете запросить сведения о своих данных, их уточнение или удаление и отозвать согласие, обратившись к Оператору.</p>
      <p className="muted small">Версия политики: demo-2026-11-28</p>
    </main>
  )
}

export default function Login({ onLogin }) {
  const [name, setName] = useState('')
  const [policyAck, setPolicyAck] = useState(false)
  const [pdConsent, setPdConsent] = useState(false)
  const [showPolicy, setShowPolicy] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const ok = name.trim() && policyAck && pdConsent

  if (showPolicy) return <Policy onClose={() => setShowPolicy(false)} />

  const submit = async (e) => {
    e.preventDefault()
    if (!ok) return
    setBusy(true); setError('')
    try {
      const r = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: name.trim(), policy_ack: policyAck, pd_consent: pdConsent }) })
      const d = await r.json().catch(() => ({}))
      if (!r.ok) throw new Error(d.detail || `Ошибка ${r.status}`)
      onLogin(d)
    } catch (err) { setError(err.message) }
    setBusy(false)
  }

  return (
    <main className="page login">
      <h2>Вход механика</h2>
      <form onSubmit={submit} className="login-form">
        <label className="field">
          <span>Имя или табельный номер</span>
          <input className="search" value={name} onChange={(e) => setName(e.target.value)} placeholder="Например, Иванов или 1024" autoFocus />
        </label>
        <button type="button" className="link-btn" onClick={() => setShowPolicy(true)}>📄 Политика обработки персональных данных</button>
        <label className="check">
          <input type="checkbox" checked={policyAck} onChange={(e) => setPolicyAck(e.target.checked)} />
          <span>Ознакомлен с политикой обработки персональных данных</span>
        </label>
        <label className="check">
          <input type="checkbox" checked={pdConsent} onChange={(e) => setPdConsent(e.target.checked)} />
          <span>Согласен на обработку персональных данных</span>
        </label>
        {error && <div className="alert">{error}</div>}
        <button className="big-btn" disabled={!ok || busy}>{busy ? 'Вход…' : 'Войти'}</button>
        <div className="muted small">Демо: пароль не нужен, подойдёт любое имя.</div>
      </form>
    </main>
  )
}

export const LEVELS = {
  expert: { icon: '🛠', title: 'Опытный — только главное', hint: 'Нормативы, страницы руководства, короткие шаги без очевидных пояснений' },
  novice: { icon: '📘', title: 'Новичок — подробно на каждом шаге', hint: 'Что сделать, зачем, каким инструментом и что считать нормой' },
}

export function LevelPicker({ onPick }) {
  return (
    <main className="page">
      <h2>Как вам удобнее?</h2>
      <div className="muted">Режим можно сменить в шапке в любой момент. Нормативы и ссылки на руководство — одинаковые в обоих режимах.</div>
      {Object.entries(LEVELS).map(([k, l]) => (
        <button key={k} className="level-opt" onClick={() => onPick(k)}>
          <span className="level-title">{l.icon} {l.title}</span>
          <span className="muted">{l.hint}</span>
        </button>
      ))}
    </main>
  )
}
