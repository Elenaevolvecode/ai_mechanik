export const getMechanic = () => { try { return JSON.parse(localStorage.getItem('mechanic') || 'null') } catch { return null } }

async function request(method, url, body) {
  const me = getMechanic()
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (me?.name) headers['X-Mechanic'] = encodeURIComponent(me.name)
  const r = await fetch(url, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.detail || `Ошибка ${r.status}`)
  return data
}

export const api = {
  vehicles: () => request('GET', '/api/vehicles'),
  me: () => request('GET', '/api/mechanics/me'),
  setLevel: (level) => request('POST', '/api/mechanics/me/level', { level }),
  config: () => request('GET', '/api/config'),
  start: (vehicle_id, session_id) => request('POST', '/api/conversations', { vehicle_id, session_id }),
  conversation: (id) => request('GET', `/api/conversations/${id}`),
  send: (id, text, lang, voice = false) => request('POST', `/api/conversations/${id}/messages`, { text, lang, voice }),
  ack: (id) => request('POST', `/api/conversations/${id}/ack_low_confidence`),
  confirm: (draftId, urgency) => request('POST', `/api/drafts/${draftId}/confirm`, urgency ? { urgency } : undefined),
  cancel: (draftId) => request('POST', `/api/drafts/${draftId}/cancel`),
  support: (id, messageIndex) => request('POST', `/api/conversations/${id}/support_requests`, { message_index: messageIndex }),
  supportRequests: () => request('GET', '/api/support_requests'),
  journal: (vehicleId) => request('GET', `/api/vehicles/${vehicleId}/journal`),
  steps: (id) => request('GET', `/api/conversations/${id}/steps`),
  summary: (id) => request('GET', `/api/conversations/${id}/summary`),
  markStep: (id, idx, done) => request('POST', `/api/conversations/${id}/steps/${idx}`, { done }),
  stepResult: (id, idx, result, comment, lang) => request('POST', `/api/conversations/${id}/steps/${idx}/result`, { result, comment: comment || null, lang }),
}

export const pageUrl = (manualId, page) => `/api/manuals/${manualId}/pages/${page}.png`
