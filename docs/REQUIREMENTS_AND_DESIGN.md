# SafeDoge — Requirements Analysis & Project Design (MVP)

**Project:** SafeDoge / Stray Dog Alert — community stray-dog reporting with AI risk scoring.
**Scope of this doc:** MVP as built in this repo (local FastAPI backend + Expo phone app on local network).
**Date:** 2026-10-14
**Related docs:** `docs/BASELINE_COMPARISON.md` (model choice), `RAG_PLAN.md` (Phase-2, out of MVP scope).

---

## 1. Problem Statement & Goals

Stray-dog encounters cause injuries and fear, but citizens have no shared, real-time view of
where risky dogs were seen. SafeDoge lets anyone photograph a sighting, get an AI risk score
(breed + emotion + reported context), and see it on a traffic-style risk map with community alerts.

MVP goals:
1. Submit a report from a phone in < 60 s (photo + GPS + optional behavior).
2. Score it with the backend AI when reachable, otherwise with an on-device fallback — never lose a report.
3. Show all reports on a map tinted green → red by risk, plus a community alerts feed.
4. Run fully on local scope for demo: backend on a laptop (`0.0.0.0:8000`), app on a physical phone (Expo Go / preview APK) over the same LAN/hotspot, with Cloudinary + Firebase as the only cloud dependencies.

Non-goals (Phase 2, see `RAG_PLAN.md`): PostgreSQL/pgvector, Ollama/Gemini RAG reasoning, chat/route agents, WebSocket live updates, hosted backend, Google/Phone auth.

---

## 2. Stakeholders & Users

| Stakeholder | Need |
|---|---|
| Citizen reporter | One-hand reporting, works on flaky network, confirmation + report ID |
| Nearby pedestrian | At-a-glance map (marker + street tint) and alerts to avoid risky streets |
| FYP evaluator | Reproducible local demo, clear AI vs fallback provenance (`aiStatus`), inspectable logs |
| Maintainer (student) | Small surface area: 4 tabs, 2 cloud services, 1 local backend, no paid infra |

---

## 3. Requirements Analysis

### 3.1 Functional requirements

| ID | Requirement | Source in repo | Priority |
|---|---|---|---|
| FR-01 | Email register/login + session restore + sign out | `src/hooks/useAuth.jsx`, `src/screens/LoginScreen.jsx`, `App.jsx` | Must |
| FR-02 | Capture up to 5 photos (camera + gallery), preview + remove | `src/screens/UploadScreen.jsx:71-92` | Must |
| FR-03 | Capture GPS + reverse-geocoded place name, block submit until GPS ready | `UploadScreen.jsx:46-61, 119` | Must |
| FR-04 | Optional behavior (`calm/alert/aggressive/attacking/pack`), dog count, attack toggle, notes | `UploadScreen.jsx:17-23, 311-383` | Must |
| FR-05 | Upload photos to Cloudinary unsigned preset, get public `secure_url`s | `src/lib/cloudinary.js:18-47` | Must |
| FR-06 | `POST /api/analyze {image_url, behavior, dog_count}` → backend returns breed/emotion/risk/breakdown/reasoning | `backend/main.py:82-102`, `backend/models.py:6-43`, `src/lib/api.js:56-117` | Must |
| FR-07 | Fallback to on-device `localRiskScore()` when backend missing/unreachable/timeout; record `aiStatus=verified/local-fallback` | `UploadScreen.jsx:submit()`, `src/lib/risk.js:94-97` | Must |
| FR-08 | Persist incident to Firestore `incidents` with AI enrichment + server timestamps | `UploadScreen.jsx` `firestore().add()` | Must |
| FR-09 | Success screen shows risk score/level/color + `AI verified` vs `Offline estimate` badge + reasoning | `UploadScreen.jsx` success view | Must |
| FR-10 | Risk map: Firestore live query (100 latest) → markers; Overpass street geometry → polylines tinted by risk; legend + top-3 list + focus-on-tap + GPS recenter | `src/screens/MapScreen.jsx`, `src/lib/overpass.js`, `src/lib/risk.js` | Must |
| FR-11 | Community alerts list with filter (all/high-risk/near), share, mute (mock data in MVP) | `src/screens/AlertsScreen.jsx` | Should (mock) |
| FR-12 | Profile screen with user card + sign out | `src/screens/ProfileScreen.jsx` | Should |
| FR-13 | `GET /health` liveness + model-loaded flag (no auth) | `backend/main.py:73-79` | Must |
| FR-14 | Dev-only structured send/receive logs for upload → analyze → Firestore → map/Overpass pipeline | `src/lib/logger.js`, `src/lib/api.js`, `UploadScreen/MapScreen/overpass.js`, `backend/main.py + pipeline.py` | Must (MVP debug) |

### 3.2 Non-functional requirements

| ID | Requirement | Design response |
|---|---|---|
| NFR-01 | Demo reliability: report never lost if backend down | Fallback path (FR-07); Firestore write outside AI `try` scope |
| NFR-02 | Latency: cover-photo analysis ≤ 25 s on LAN; map streets degrade gracefully per-incident | `analyzeImage()` 25 s `AbortController`; Overpass per-incident `try/catch → []` |
| NFR-03 | Mobile data frugality | Analyze cover photo only (not all 5); Overpass capped to 12 nearest incidents, 350 m radius |
| NFR-04 | Privacy | Logs redact email, truncate URLs, summarize polylines (count + endpoints); no PII in backend logs beyond URL tail |
| NFR-05 | Observability | `[TAG][EVENT] {...}` logs in Metro + uvicorn; `aiStatus/aiError/analyzedAt` in Firestore for post-demo audit |
| NFR-06 | Portability | `EXPO_PUBLIC_BACKEND_URL` per network; `CORS_ORIGINS=*` for local MVP only; `usesCleartextTraffic:true` for `http://` LAN |
| NFR-07 | No paid infra in MVP | Cloudinary free unsigned preset; Firebase Auth/Firestore; ONNX CPU (no torch on server) |

### 3.3 Constraints & assumptions

- Backend model files ship in `models/` (`dog_risk_model.onnx` + 4 JSONs); missing files → `/health` reports `loading`, `/api/analyze` 503.
- `POST /api/analyze` requires a **direct image file URL** (`content-type: image/*`). Page/viewer URLs (Unsplash pages, Drive preview) correctly fail 422/500 — the app always sends Cloudinary `secure_url`s so this holds.
- `EXPO_PUBLIC_*` is baked at Expo start/build time: LAN IP change (e.g. `192.168.128.72` → hotspot `192.168.43.x`) requires `.env` update + `npx expo start --clear` (Expo Go) or APK rebuild (preview profile).
- Phone + PC must share one L2 network (same Wi-Fi or phone hotspot); hotel/college AP isolation forces `--tunnel` for the bundle, but `/api/analyze` still needs LAN.
- Windows firewall must allow inbound TCP 8000 (backend) + 8081 (Metro); hotspot networks are `Public` profile (strictest).
- Alerts tab is mock data in MVP; map is the source of truth for real incidents.

---

## 4. System Architecture (MVP)

```
 Phone (Expo Go / preview APK, same LAN)
 ┌──────────────────────────────────────────────────┐
 │ Report tab: camera/gallery → GPS → behavior form │
 │  1. uploadToCloudinary() → secure_url(s)         │
 │  2. analyzeImage(url[0]) → POST :8000/api/analyze│
 │  3. firestore().collection('incidents').add()    │
 │ Map tab: onSnapshot(incidents) + Overpass streets│
 │ Alerts tab: mock list (Phase-2 → real feed)      │
 │ Auth: Firebase email/password (useAuth)          │
 └──────┬───────────────┬───────────────┬───────────┘
        │ https         │ http LAN      │ https
        ▼               ▼               ▼
  Cloudinary      Laptop backend    Firebase
  (images)        FastAPI :8000     (Auth + Firestore)
                  ONNX CPU model
                  breed(120)+emotion(4)
                  → risk 0-100
```

### 4.1 Tech stack

- **Mobile:** Expo SDK 51, React Native 0.74, React Navigation (stack + bottom tabs), `react-native-maps` (Google provider on Android), `expo-image-picker/location`, `@react-native-firebase/{app,auth,firestore}`.
- **Backend:** FastAPI + uvicorn, `onnxruntime` CPU, `pillow` + `numpy` preprocess, `httpx` image fetch, `pydantic` schemas, `python-dotenv` config.
- **Model:** EfficientNet-B0 multi-task (breed 120 Stanford Dogs + emotion 4), ONNX export; risk tables in `models/*.json` (see `BASELINE_COMPARISON.md` for why EfficientNet-B0 over ResNet50/YOLO baselines).
- **Cloud (MVP):** Cloudinary unsigned upload; Firebase Auth + Firestore; Overpass API (no key) for street geometry.

---

## 5. Project Design

### 5.1 Mobile app design

**Navigation** (`App.jsx`, `src/navigation/TabNavigator.jsx`): `AuthProvider → NavigationContainer → (Login | MainTabs: Report/Map/Alerts/Profile)`. Splash held until `useAuth.loading` resolves.

**Report flow** (`UploadScreen.jsx:submit()`):
1. Validate user/photos/GPS → `uploading=true`, progress 5 %.
2. Sequential Cloudinary uploads → progress to 75 %; log `[UPLOAD][CLOUDINARY_DONE]`.
3. If `EXPO_PUBLIC_BACKEND_URL` set → `POST /api/analyze` (cover photo) → `aiStatus=verified`; on `BACKEND_UNREACHABLE/TIMEOUT/HTTP_*` → `localRiskScore()` → `aiStatus=local-fallback` + `aiError`. If URL unset → skip with `[UPLOAD][ANALYZE_SKIPPED]`.
4. Log `[MAP-WRITE][FIRESTORE_SEND]` → `incidents.add()` → `[MAP-WRITE][FIRESTORE_ACK]` with latency; on Firestore error log `[MAP-WRITE][FIRESTORE_ERROR]` + alert.
5. Success screen: risk box (score/level/color), `AI verified` vs `Offline estimate` badge, breed/emotion + reasoning when present, report ID (first 8 chars), storage locations, session history.

**Map** (`MapScreen.jsx`): GPS → `region/userLoc`; `onSnapshot(limit 100)` → log `[MAP-READ][FIRESTORE_RECV]` (count, coords coverage, sample AI fields); `refreshStreets()` sorts by distance to region, caps 12, `fetchNearbyStreets()` each (log `OVERPASS_SEND/RECV/ERROR`), tints by `riskToColor(riskScore)`, dedupes by OSM way id keeping max risk, logs `[MAP-STREET][AGG_DONE]`; renders `<Polyline>` + `<Marker>`; bottom card lists top-3 by score.

**Risk engine (shared):** `src/lib/risk.js` ↔ `backend/risk.py` kept in sync: `score = round(0.30*breed + 0.35*emotion + 0.35*context)`, `context = BEHAVIOR_RISK[behavior] + min(15,(n-1)*8)`, thresholds 80/60/40/20 → SEVERE/HIGH/MODERATE/LOW/MINIMAL, green→red `COLOR_STOPS` interpolation. Client `localRiskScore()` = same formula with breed/posture defaulted to 50.

### 5.2 Backend design

**Lifecycle** (`main.py:lifespan`): load `DogModel(ONNX_PATH)` + `RiskTable(MODEL_DIR)` once → `AnalysisPipeline`; `/health` reflects `pipeline is not None`.

**`POST /api/analyze`** (`main.py:82-102`, `pipeline.py:75-112`):
1. Log `[ANALYZE_RECV] behavior/dog_count/url-tail`.
2. `download_image()`: `httpx` GET (15 s timeout, 10 MB cap, follow redirects) → warn on non-image content-type → log `[IMG_DOWNLOAD] bytes/content_type`.
3. `DogModel.predict()`: Resize-256 → CenterCrop-224 → ImageNet normalize → ONNX `[breed_logits(120), emotion_logits(4)]` → softmax → indices + confidences.
4. `RiskTable`: index → display name → normalized risk score (dirty-key tolerant, fallback 50).
5. `risk.calculate_risk()`: score/level/color + per-axis `{risk, weight, contribution}` breakdown.
6. Fallback deterministic `reasoning` (Phase-2 hook for RAG/Gemini); log `[ANALYZE_SEND] breed/emotion/risk/level`.
7. Errors: `httpx.HTTPError → 422`, `ValueError (too large/bad image) → 422`, other → 500 without traceback leak. Optional `X-API-Key` enforced only when `BACKEND_API_KEY` set (empty in local MVP).

**Config** (`config.py`, `backend/.env`): `ENVIRONMENT/LOG_LEVEL/PORT`, `MODEL_DIR + ONNX_MODEL_FILE`, `BACKEND_API_KEY`, `CORS_ORIGINS` (MVP `*`), `MAX_IMAGE_BYTES/DOWNLOAD_TIMEOUT_SECONDS`. Frontend mirror: root `.env` (`CLOUDINARY_*`, `EXPO_PUBLIC_BACKEND_URL`, `EXPO_PUBLIC_BACKEND_API_KEY`, `EXPO_PUBLIC_ENABLE_MAP_LOGS`).

### 5.3 Data design (Firestore `incidents`)

Written by app, read by map. Backward-compatible: old clients ignore new nullable fields; map only needs `latitude/longitude/riskScore`.

| Field | Type | Producer |
|---|---|---|
| `reportedBy`, `userEmail` | string | `useAuth` user |
| `latitude`, `longitude`, `locationName` | number, number, string | expo-location + reverse geocode |
| `behavior`, `dogCount`, `reportedAttack`, `notes`, `photoUrls[]`, `status='pending'` | mixed | form + Cloudinary |
| `riskScore`, `riskLevel`, `riskColor`, `detectedDogs` | number, string, string, number | backend AI or local fallback |
| `breed`, `breedConfidence`, `emotion`, `emotionConfidence`, `aiReasoning`, `aiBreakdown` | nullable | backend only (null on fallback) |
| `aiStatus` (`verified/local-fallback`), `aiError`, `analyzedAt`, `createdAt` | mixed | client provenance |

### 5.4 Local-MVP networking design

- Backend binds `0.0.0.0:8000`; Metro binds `:8081`; both must be reachable from phone.
- Same-Wi-Fi mode: `.env` = `http://<PC-ipconfig-IPv4>:8000` (e.g. `192.168.128.72`), `expo start --clear --lan`.
- Hotspot mode: PC joins phone hotspot → new PC IP (`192.168.43.x`-style) → update `.env` + restart both servers; open firewall Public TCP 8000/8081; re-scan QR (manifest `hostUri` must show new IP).
- `GET /health` from phone browser is the gate before any app testing; `POST /api/analyze` with a direct image URL is the gate before app submit testing.

### 5.5 Logging design (MVP observability)

`src/lib/logger.js:mlog(tag, event, data)` — `__DEV__`-only, kill-switch `EXPO_PUBLIC_ENABLE_MAP_LOGS`, redacts email, truncates URLs, summarizes polylines. Key events: `UPLOAD/CLOUDINARY_SEND|DONE`, `UPLOAD/ANALYZE_SEND|RECV|ERROR|TIMEOUT|UNREACHABLE|FALLBACK|SKIPPED`, `MAP-WRITE/FIRESTORE_SEND|ACK|ERROR`, `MAP-READ/FIRESTORE_RECV|ERROR`, `MAP-STREET/OVERPASS_SEND|RECV|ERROR`, `MAP-STREET/AGG_START|STREET_BATCH|AGG_DONE`, `MAP-UI/FOCUS`, `BACKEND/HEALTH_SEND|RECV`; backend: `[ANALYZE_RECV/SEND]`, `[IMG_DOWNLOAD]`.

---

## 6. Verification Plan (what the owner runs)

1. Backend venv: `pip install -r requirements.txt` → `uvicorn main:app --host 0.0.0.0 --port 8000` → PC `GET /health` → `model_loaded:true`.
2. Phone browser `GET http://<PC-IP>:8000/health` → same JSON (proves LAN + firewall).
3. `POST /api/analyze` with direct image URL (Cloudinary `secure_url` or `picsum.photos`) → 200 + backend `[ANALYZE_SEND]` log. Page/viewer URLs must fail (proves guardrails).
4. Expo Go `npx expo start --clear` → submit 1 photo, backend ON → `AI verified`, `aiStatus=verified`; backend OFF → `Offline estimate`, `local-fallback`; map shows new marker + `AGG_DONE`.
5. APK path (final demo only): rebuild `preview` profile after freezing `.env`, reinstall, repeat step 4.

---

## 7. Risks & Mitigations

| Risk | Mitigation in design |
|---|---|
| Backend unreachable mid-demo | Fallback scoring + `aiStatus` provenance; report never blocked |
| DHCP IP churn breaks `.env` | IP discovery step in §5.4; Expo Go for iteration, APK rebuilt last |
| Overpass rate limits / slow streets | 12-incident cap, 350 m radius, per-incident isolation, cached until region/incidents change |
| Non-image URLs crash scoring | Content-type warn + 422/500 mapping; app only sends Cloudinary direct URLs |
| Firewall/AP isolation blocks phone | Phone-browser gates for `:8081` and `:8000` before app testing; `--tunnel` escape hatch for bundle (LAN still needed for AI) |
| Mock alerts confuse evaluators | Documented as mock; map + Firestore are the real-data proof |

---

## 8. Future Work (out of MVP)

Per `RAG_PLAN.md`: replace mock Alerts with `GET /api/incidents`; multi-photo averaging; Postgres + pgvector incident/knowledge store; Ollama/Gemini RAG reasoning + safety chat/route agents; rate limiting + API-key enforcement + HTTPS hosted backend; Google/Phone auth + password reset.
