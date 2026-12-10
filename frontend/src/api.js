// Backend base URL: VITE_API_URL in production, the Vite dev proxy (/api) locally.
export const API = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

export async function health() {
  const r = await fetch(`${API}/health`, { cache: 'no-store' })
  if (!r.ok) throw new Error(`health ${r.status}`)
  return r.json()
}

export async function decide(event) {
  const t0 = performance.now()
  const r = await fetch(`${API}/decide`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(event),
  })
  let body
  try { body = await r.json() } catch { body = null }
  return { status: r.status, body, ms: Math.round(performance.now() - t0) }
}

export async function session(id) {
  const r = await fetch(`${API}/demo/sessions/${encodeURIComponent(id)}`, { cache: 'no-store' })
  if (r.status === 404) return null
  if (!r.ok) throw new Error(`session ${r.status}`)
  return r.json()
}
