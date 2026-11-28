import { API_URL } from './config'

async function req(path, opts = {}) {
  const res = await fetch(`${API_URL}${path}`, {
    headers: opts.body instanceof FormData ? {} : { 'Content-Type': 'application/json' },
    ...opts,
  })
  let data = null
  try {
    data = await res.json()
  } catch {
    /* empty body */
  }
  if (!res.ok) throw new Error((data && data.detail) || `Request failed (${res.status})`)
  return data
}

export const api = {
  health: () => req('/api/health'),
  ledger: () => req('/api/ledger'),
  summary: () => req('/api/summary'),
  voiceCommand: (transcript, confidence, pending) =>
    req('/api/voice-command', { method: 'POST', body: JSON.stringify({ transcript, confidence, pending }) }),
  undo: (commandId) => req('/api/undo', { method: 'POST', body: JSON.stringify({ command_id: commandId ?? null }) }),
  markOrdered: (ids) => req('/api/restock/mark-ordered', { method: 'POST', body: JSON.stringify({ ids: ids ?? null }) }),
  setPhone: (id, phone) => req(`/api/customers/${id}`, { method: 'PATCH', body: JSON.stringify({ phone }) }),
  transcribe: (blob) => {
    const fd = new FormData()
    const ext = blob.type.includes('mp4') ? 'mp4' : blob.type.includes('ogg') ? 'ogg' : 'webm'
    fd.append('audio', blob, `speech.${ext}`)
    return req('/api/transcribe', { method: 'POST', body: fd })
  },
}

export const rupee = (v) => '₹' + Math.round(Number(v || 0)).toLocaleString('en-IN')
