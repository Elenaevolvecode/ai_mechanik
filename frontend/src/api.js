async function request(method, url, body) {
  const r = await fetch(url, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.detail || `Ошибка ${r.status}`)
  return data
}

export const api = {
  vehicles: () => request('GET', '/api/vehicles'),
  config: () => request('GET', '/api/config'),
  start: (vehicle_id, session_id) => request('POST', '/api/conversations', { vehicle_id, session_id }),
  conversation: (id) => request('GET', `/api/conversations/${id}`),
  send: (id, text, lang, voice = false) => request('POST', `/api/conversations/${id}/messages`, { text, lang, voice }),
  ack: (id) => request('POST', `/api/conversations/${id}/ack_low_confidence`),
  confirm: (draftId, urgency) => request('POST', `/api/drafts/${draftId}/confirm`, urgency ? { urgency } : undefined),
  cancel: (draftId) => request('POST', `/api/drafts/${draftId}/cancel`),
}

export const pageUrl = (manualId, page) => `/api/manuals/${manualId}/pages/${page}.png`
