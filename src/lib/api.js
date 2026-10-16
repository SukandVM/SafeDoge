// ─────────────────────────────────────────────────────────────
// SafeDoge backend API client (MVP — local scope).
// Flow: photo -> Cloudinary (public URL) -> POST /api/analyze
//       -> backend computes risk -> phone receives risk JSON.
//
// Config via root .env (baked at Expo start time):
//   EXPO_PUBLIC_BACKEND_URL=http://<PC-LAN-IP>:8000
//   EXPO_PUBLIC_BACKEND_API_KEY= (empty for local MVP)
// ─────────────────────────────────────────────────────────────
import { mlog } from './logger'

function baseUrl() {
  const raw = process.env.EXPO_PUBLIC_BACKEND_URL || ''
  return raw.replace(/\/+$/, '')
}

function apiKey() {
  return process.env.EXPO_PUBLIC_BACKEND_API_KEY || ''
}

export function getBackendUrl() {
  return baseUrl()
}

export function isBackendConfigured() {
  return baseUrl().length > 0
}

/**
 * GET /health — liveness + model status (no auth).
 */
export async function healthCheck(timeoutMs = 5000) {
  const base = baseUrl()
  if (!base) throw new Error('BACKEND_URL_MISSING')
  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), timeoutMs)
  mlog('BACKEND', 'HEALTH_SEND', { url: `${base}/health` })
  try {
    const res = await fetch(`${base}/health`, { signal: ctrl.signal })
    const json = await res.json()
    mlog('BACKEND', 'HEALTH_RECV', { status: res.status, body: json })
    if (!res.ok) throw new Error(`HEALTH_HTTP_${res.status}`)
    return json
  } catch (err) {
    if (err?.name === 'AbortError') throw new Error('BACKEND_TIMEOUT')
    throw err
  } finally {
    clearTimeout(t)
  }
}

/**
 * POST /api/analyze — backend computes breed/emotion/risk from image URL.
 * Returns the full AnalyzeResponse JSON.
 */
export async function analyzeImage(imageUrl, behavior, dogCount, timeoutMs = 25000) {
  const base = baseUrl()
  if (!base) throw new Error('BACKEND_URL_MISSING')
  if (!imageUrl) throw new Error('IMAGE_URL_MISSING')

  const body = {
    image_url: imageUrl,
    behavior: behavior || null,
    dog_count: dogCount ? parseInt(dogCount, 10) : null,
  }

  const headers = { 'Content-Type': 'application/json' }
  const key = apiKey()
  if (key) headers['X-API-Key'] = key

  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), timeoutMs)
  const started = Date.now()
  mlog('UPLOAD', 'ANALYZE_SEND', {
    url: `${base}/api/analyze`,
    imageUrl,
    behavior: body.behavior,
    dogCount: body.dog_count,
  })

  try {
    const res = await fetch(`${base}/api/analyze`, {
      method: 'POST',
      headers,
      body: JSON.stringify(body),
      signal: ctrl.signal,
    })
    const json = await res.json().catch(() => ({}))
    const latencyMs = Date.now() - started
    if (!res.ok) {
      mlog('UPLOAD', 'ANALYZE_ERROR', { status: res.status, detail: json?.detail, latencyMs })
      const err = new Error(json?.detail || `ANALYZE_HTTP_${res.status}`)
      err.code = `HTTP_${res.status}`
      throw err
    }
    mlog('UPLOAD', 'ANALYZE_RECV', {
      breed: json?.breed,
      emotion: json?.emotion,
      risk_score: json?.risk_score,
      risk_level: json?.risk_level,
      latencyMs,
    })
    return json
  } catch (err) {
    if (err?.name === 'AbortError') {
      mlog('UPLOAD', 'ANALYZE_TIMEOUT', { timeoutMs })
      throw new Error('BACKEND_TIMEOUT')
    }
    if (err?.message === 'Network request failed') {
      mlog('UPLOAD', 'ANALYZE_UNREACHABLE', { url: base })
      throw new Error('BACKEND_UNREACHABLE')
    }
    throw err
  } finally {
    clearTimeout(t)
  }
}
