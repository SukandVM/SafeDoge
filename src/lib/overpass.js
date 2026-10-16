// ─────────────────────────────────────────────────────────────
// OpenStreetMap Overpass helper — fetches real street geometry
// around a point so the app can tint ONLY the roads, exactly like
// Google Maps traffic. Public API, no key required.
// ─────────────────────────────────────────────────────────────

import { mlog } from './logger'

const OVERPASS_URL = 'https://overpass-api.de/api/interpreter'

// Road classes Google-Maps-traffic-style tinting cares about.
const HIGHWAY_RE = '(residential|primary|secondary|tertiary|unclassified|living_street|pedestrian|service|road)'

/**
 * Fetch street polylines within `radius` meters of a coordinate.
 * @returns [{ id, name, highway, coordinates: [{latitude, longitude}] }]
 */
export async function fetchNearbyStreets({ latitude, longitude }, radius = 350) {
  const query = `[out:json][timeout:25];
(
  way(around:${radius},${latitude.toFixed(6)},${longitude.toFixed(6)})[highway~"${HIGHWAY_RE}"];
);
out body geom;`

  mlog('MAP-STREET', 'OVERPASS_SEND', { latitude, longitude, radius, queryLength: query.length })
  const started = Date.now()
  const res = await fetch(OVERPASS_URL, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: 'data=' + encodeURIComponent(query),
  })
  if (!res.ok) {
    mlog('MAP-STREET', 'OVERPASS_ERROR', { status: res.status })
    throw new Error(`Overpass error ${res.status}`)
  }

  const data = await res.json()
  const streets = []
  for (const el of data.elements || []) {
    if (el.type !== 'way' || !Array.isArray(el.geometry) || el.geometry.length < 2) continue
    streets.push({
      id: el.id,
      name: el.tags?.name,
      highway: el.tags?.highway,
      coordinates: el.geometry.map(g => ({ latitude: g.lat, longitude: g.lon })),
    })
  }
  mlog('MAP-STREET', 'OVERPASS_RECV', {
    latitude,
    longitude,
    wayCount: streets.length,
    rawElements: (data.elements || []).length,
    firstWay: streets[0] ? { id: streets[0].id, name: streets[0].name, points: streets[0].coordinates.length } : null,
    latencyMs: Date.now() - started,
  })
  return streets
}