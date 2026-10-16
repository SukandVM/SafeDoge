"""Risk scoring — Python mirror of src/lib/risk.js.

The 0-100 score maps onto a Google-Maps-traffic-style spectrum:
green -> yellow -> orange -> red. Thresholds and color stops MUST stay
in sync with the frontend; MapScreen colors markers and streets from the
``riskScore`` stored in Firestore.

Formula (weighted cumulative):
    score = round(0.30 * breed_risk + 0.35 * emotion_risk + 0.35 * context_risk)
"""

# Score stops for the green -> red spectrum (mirrors risk.js COLOR_STOPS).
COLOR_STOPS = [
    (0, "#22C55E"),    # green   — clear
    (25, "#84CC16"),   # green   — yellow-green
    (50, "#FACC15"),   # yellow  — light
    (75, "#F97316"),   # orange  — heavy
    (100, "#DC2626"),  # red     — severe
]

# User-reported behavior -> context risk axis (mirrors risk.js BEHAVIOR_RISK).
BEHAVIOR_RISK = {
    "calm": 18,
    "alert": 60,
    "aggressive": 100,
    "attacking": 100,
    "pack": 55,
}

W_BREED = 0.30
W_EMOTION = 0.35
W_CONTEXT = 0.35

DEFAULT_RISK = 50


def _hex_to_rgb(hex_str: str) -> tuple:
    n = int(hex_str.lstrip("#"), 16)
    return ((n >> 16) & 255, (n >> 8) & 255, n & 255)


def _rgb_to_hex(rgb: tuple) -> str:
    return "#" + "".join(f"{v:02x}" for v in rgb)


def risk_to_color(score: float) -> str:
    """Map a 0-100 risk score onto the green -> red spectrum."""
    clamped = max(0, min(100, score or 0))
    for (a_at, a_hex), (b_at, b_hex) in zip(COLOR_STOPS, COLOR_STOPS[1:]):
        if a_at <= clamped <= b_at:
            t = (clamped - a_at) / (b_at - a_at)
            blended = tuple(
                round(av + (bv - av) * t)
                for av, bv in zip(_hex_to_rgb(a_hex), _hex_to_rgb(b_hex))
            )
            return _rgb_to_hex(blended)
    return COLOR_STOPS[-1][1]


def risk_level(score: float) -> str:
    """Bucket a 0-100 score into a severity label (mirrors risk.js)."""
    if score >= 80:
        return "SEVERE"
    if score >= 60:
        return "HIGH"
    if score >= 40:
        return "MODERATE"
    if score >= 20:
        return "LOW"
    return "MINIMAL"


def pack_bonus(dog_count: int | None) -> int:
    """Pack bonus — dogs in groups are riskier (+8 per extra dog, cap +15)."""
    if not dog_count or dog_count <= 1:
        return 0
    return min(15, (dog_count - 1) * 8)


def context_risk(behavior: str | None, dog_count: int | None) -> int:
    """Context axis from user-reported behavior + pack size.

    Falls back to DEFAULT_RISK when the app sends no context.
    """
    base = BEHAVIOR_RISK.get((behavior or "").strip().lower(), DEFAULT_RISK)
    return min(100, base + pack_bonus(dog_count))


def cumulative_risk(
    breed_risk: float | None,
    emotion_risk: float | None,
    context: float | None,
) -> int:
    """Weighted cumulative score (mirrors risk.js cumulativeRisk)."""
    return round(
        W_BREED * (breed_risk if breed_risk is not None else DEFAULT_RISK)
        + W_EMOTION * (emotion_risk if emotion_risk is not None else DEFAULT_RISK)
        + W_CONTEXT * (context if context is not None else DEFAULT_RISK)
    )


def calculate_risk(
    breed_risk: float,
    emotion_risk: float,
    behavior: str | None = None,
    dog_count: int | None = None,
) -> dict:
    """Full risk assessment: score, level, color, per-axis breakdown."""
    ctx = context_risk(behavior, dog_count)
    score = cumulative_risk(breed_risk, emotion_risk, ctx)
    return {
        "risk_score": score,
        "risk_level": risk_level(score),
        "risk_color": risk_to_color(score),
        "breakdown": {
            "breed": {
                "risk": breed_risk,
                "weight": W_BREED,
                "contribution": round(W_BREED * breed_risk, 1),
            },
            "emotion": {
                "risk": emotion_risk,
                "weight": W_EMOTION,
                "contribution": round(W_EMOTION * emotion_risk, 1),
            },
            "context": {
                "risk": ctx,
                "weight": W_CONTEXT,
                "contribution": round(W_CONTEXT * ctx, 1),
            },
        },
    }
