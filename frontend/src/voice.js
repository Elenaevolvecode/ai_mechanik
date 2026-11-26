// Голосовой ввод (Web Speech API, работает в Chrome / Safari по HTTPS) и озвучивание ответа.
export const LANGS = [
  { code: 'ru', speech: 'ru-RU', label: 'RU', name: 'Русский' },
  { code: 'uz', speech: 'uz-UZ', label: 'UZ', name: "O'zbek" },
  { code: 'tg', speech: 'tg-TJ', label: 'TJ', name: 'Тоҷикӣ' },
  { code: 'ky', speech: 'ky-KG', label: 'KG', name: 'Кыргызча' },
  { code: 'kk', speech: 'kk-KZ', label: 'KZ', name: 'Қазақша' },
  { code: 'en', speech: 'en-US', label: 'EN', name: 'English' },
]
export const speechCode = (code) => (LANGS.find((l) => l.code === code) || LANGS[0]).speech

const Recognition = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
export const canListen = Boolean(Recognition)
export const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window

export function listen(lang, { onInterim, onFinal, onEnd, onError }) {
  const r = new Recognition()
  r.lang = speechCode(lang)
  r.interimResults = true
  r.maxAlternatives = 1
  r.continuous = false
  let final = ''
  r.onresult = (e) => {
    let interim = ''
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const t = e.results[i][0].transcript
      if (e.results[i].isFinal) final += t
      else interim += t
    }
    onInterim?.((final + interim).trim())
  }
  r.onerror = (e) => onError?.(e.error)
  r.onend = () => { if (final.trim()) onFinal?.(final.trim()); onEnd?.() }
  r.start()
  return () => r.stop()
}

// Текст для озвучивания: без markdown, ссылок на страницы и служебных символов
export function plain(md) {
  return md
    .replace(/\[([^\]]+)\]\(page:[^)]+\)/g, '')
    .replace(/[*_#>`]/g, '')
    .replace(/\n{2,}/g, '. ')
    .replace(/\s+/g, ' ')
    .trim()
}

export function speak(text, lang, onEnd) {
  if (!canSpeak) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(plain(text))
  u.lang = speechCode(lang)
  u.rate = 1
  u.onend = onEnd
  window.speechSynthesis.speak(u)
}

export const stopSpeaking = () => canSpeak && window.speechSynthesis.cancel()
