// ─────────────────────────────────────────────────────────────
// SafeDoge backend API client (MVP — hosted or local).
// Flow: photo -> Cloudinary (public URL) -> POST /api/analyze
//       -> backend computes risk -> phone receives risk JSON.
//
// Config via root .env (baked at Expo start time):
//   EXPO_PUBLIC_BACKEND_URL=https://<render-url>  (or http://<LAN-IP>:8000)
//   EXPO_PUBLIC_BACKEND_API_KEY= (must match server BACKEND_API_KEY)
//
// Render free tier sleeps after ~15 min idle; first call may take ~60 s
// to wake. Timeouts are 90 s to cover cold start + inference.
// ─────────────────────────────────────────────────────────────
import { mlog } from './logger'

const DEFAULT_TIMEOUT_MS = 90000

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
 * Long default: can be the first request that wakes a slept service.
 */
export async function healthCheck(timeoutMs = DEFAULT_TIMEOUT_MS) {
  const base = baseUrl()
  if (!base) throw new Error('BACKEND_URL_MISSING')
  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), timeoutMs)
  mlog('BACKEND', 'HEALTH_SEND', { url: `${base}/health`, timeoutMs })
  try {
    const res = await fetch(`${base}/health`, { signal: ctrl.signal })
    const json = await res.json()
    mlog('BACKEND', 'HEALTH_RECV', { status: res.status, body: json })
    if (!res.ok) throw new Error(`HEALTH_HTTP_${res.status}`)
    return json
  } catch (err) {
    if (err?.name === 'AbortError') {
      mlog('BACKEND', 'HEALTH_TIMEOUT', { timeoutMs })
      throw new Error('BACKEND_TIMEOUT')
    }
    if (err?.message === 'Network request failed') {
      mlog('BACKEND', 'HEALTH_UNREACHABLE', { url: base })
      throw new Error('BACKEND_UNREACHABLE')
    }
    throw err
  } finally {
    clearTimeout(t)
  }
}

/**
 * Best-effort warm-up ping (no auth on /health).
 * Fires in background to wake a slept hosted backend before submit.
 * Never throws — warm-up failure must not block the app.
 */
export async function warmupBackend() {
  if (!isBackendConfigured()) {
    mlog('BACKEND', 'WARMUP_SKIP', { reason: 'BACKEND_URL_MISSING' })
    return null
  }
  try {
    const health = await healthCheck(DEFAULT_TIMEOUT_MS)
    mlog('BACKEND', 'WARMUP_OK', health)
    return health
  } catch (err) {
    mlog('BACKEND', 'WARMUP_FAIL', { reason: err?.message })
    return null
  }
}

async function postAnalyze(base, body, headers, timeoutMs) {
  const ctrl = new AbortController()
  const t = setTimeout(() => ctrl.abort(), timeoutMs)
  const started = Date.now()
  mlog('UPLOAD', 'ANALYZE_SEND', {
    url: `${base}/api/analyze`,
    imageUrl: body.image_url,
    behavior: body.behavior,
    dogCount: body.dog_count,
    timeoutMs,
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
      const timeoutErr = new Error('BACKEND_TIMEOUT')
      timeoutErr.code = 'BACKEND_TIMEOUT'
      throw timeoutErr
    }
    if (err?.message === 'Network request failed') {
      mlog('UPLOAD', 'ANALYZE_UNREACHABLE', { url: base })
      const netErr = new Error('BACKEND_UNREACHABLE')
      netErr.code = 'BACKEND_UNREACHABLE'
      throw netErr
    }
    throw err
  } finally {
    clearTimeout(t)
  }
}

/**
 * POST /api/analyze — backend computes breed/emotion/risk from image URL.
 * Sends X-API-Key when configured. On timeout: one healthCheck + one retry
 * (covers Render cold-sleep mid-session).
 */
export async function analyzeImage(imageUrl, behavior, dogCount, timeoutMs = DEFAULT_TIMEOUT_MS) {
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

  try {
    return await postAnalyze(base, body, headers, timeoutMs)
  } catch (err) {
    if (err?.code !== 'BACKEND_TIMEOUT') throw err

    mlog('UPLOAD', 'ANALYZE_RETRY_PREP', { reason: 'timeout -> healthCheck -> retry once' })
    try {
      await healthCheck(DEFAULT_TIMEOUT_MS)
    } catch {
      throw err // still down/sleeping — surface original timeout
    }
    return postAnalyze(base, body, headers, timeoutMs)
  }
}
