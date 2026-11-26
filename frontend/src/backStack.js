// Кнопка «Назад» телефона закрывает верхний экран приложения (History API), а не сворачивает его.
import { useEffect, useRef } from 'react'

const stack = [] // [{ id, close }]
let skipPops = 0
let seq = 0

window.addEventListener('popstate', () => {
  if (skipPops > 0) { skipPops -= 1; return }
  const top = stack.pop()
  if (top) top.close()
})

// active=true — экран открыт (в историю кладётся запись); onClose вызывается при «Назад»
export function useBack(active, onClose) {
  const entry = useRef(null)
  const closeRef = useRef(onClose)
  closeRef.current = onClose
  useEffect(() => {
    if (active && !entry.current) {
      entry.current = { id: ++seq, close: () => { entry.current = null; closeRef.current() } }
      stack.push(entry.current)
      history.pushState({ app: entry.current.id }, '')
    } else if (!active && entry.current) {
      // закрыли кнопкой в интерфейсе — убираем свою запись из истории
      const i = stack.indexOf(entry.current)
      if (i >= 0) stack.splice(i, 1)
      entry.current = null
      if (i >= 0 && i === stack.length) { skipPops += 1; history.back() }
    }
  }, [active])
  useEffect(() => () => {
    // экран размонтирован (например, открылся чат) — запись больше не обрабатываем
    if (entry.current) {
      const i = stack.indexOf(entry.current)
      if (i >= 0) stack.splice(i, 1)
      entry.current = null
    }
  }, [])
}
