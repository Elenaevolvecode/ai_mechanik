import { useEffect, useState } from 'react'
import { pageUrl } from './api.js'

// Страница PDF картинкой (рендер на сервере), с увеличением и листанием соседних страниц
export default function PageViewer({ page, onClose }) {
  const [p, setP] = useState(page.page)
  const [zoom, setZoom] = useState(1)
  const [loading, setLoading] = useState(true)
  useEffect(() => setLoading(true), [p])
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  const title = p === page.page ? page.title : `${page.title.replace(/стр\. \d+/, '')}стр. ${p}`.replace(/, ,/, ',')

  return (
    <div className="modal" onClick={onClose}>
      <div className="modal-body" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <span className="modal-title">{title}{p !== page.page && <span className="muted"> (соседняя)</span>}</span>
          <button className="close-btn" onClick={onClose} aria-label="Закрыть">✕</button>
        </div>
        <div className="page-scroll">
          {loading && <div className="muted page-loading">Загрузка страницы…</div>}
          <img src={pageUrl(page.manualId, p) + `?zoom=${zoom > 1 ? 2.2 : 1.6}`} alt={title}
            style={{ width: `${zoom * 100}%` }} onLoad={() => setLoading(false)} onError={() => setLoading(false)} />
        </div>
        <div className="page-tools">
          <button onClick={() => setP(Math.max(1, p - 1))}>◀ стр. {p - 1}</button>
          <button onClick={() => setZoom(zoom === 1 ? 2 : 1)}>{zoom === 1 ? '🔍 Крупнее' : '🔍 Мельче'}</button>
          <button onClick={() => setP(p + 1)}>стр. {p + 1} ▶</button>
        </div>
      </div>
    </div>
  )
}
