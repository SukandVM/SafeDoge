// ─────────────────────────────────────────────────────────────
// SafeDoge mobile logger — send/receive tracing for MVP.
// All logs are __DEV__-only so release builds stay clean.
// Set EXPO_PUBLIC_ENABLE_MAP_LOGS=false to silence map chatter.
// ─────────────────────────────────────────────────────────────

const ENABLED = process.env.EXPO_PUBLIC_ENABLE_MAP_LOGS !== 'false'

function timestamp() {
  const d = new Date()
  return d.toTimeString().slice(0, 8)
}

function sanitize(data) {
  if (!data || typeof data !== 'object') return data
  const out = { ...data }
  // Redact PII / shrink bulky fields
  if (typeof out.userEmail === 'string') out.userEmail = '***@***'
  if (typeof out.imageUrl === 'string' && out.imageUrl.length > 48) {
    out.imageUrl = '...' + out.imageUrl.slice(-40)
  }
  if (typeof out.photoUrl === 'string' && out.photoUrl.length > 48) {
    out.photoUrl = '...' + out.photoUrl.slice(-40)
  }
  if (Array.isArray(out.coordinates)) {
    out.coordinates = {
      points: out.coordinates.length,
      first: out.coordinates[0],
      last: out.coordinates[out.coordinates.length - 1],
    }
  }
  if (Array.isArray(out.ids)) out.ids = out.ids.slice(0, 5)
  return out
}

export function mlog(tag, event, data) {
  if (!ENABLED || !__DEV__) return
  try {
    const payload = data === undefined ? '' : ' ' + JSON.stringify(sanitize(data))
    // eslint-disable-next-line no-console
    console.log(`[${timestamp()}][${tag}][${event}]${payload}`)
  } catch {
    // logging must never crash the app
  }
}

export function truncateUrl(url = '') {
  if (typeof url !== 'string') return ''
  return url.length > 48 ? '...' + url.slice(-40) : url
}
