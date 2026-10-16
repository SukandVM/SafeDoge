"""Label and risk lookups backed by the JSONs in models/.

Files (exported from the Kaggle notebook):
    breed_labels.json        {"0": "Afghan hound", ...}   Stanford Dogs display names
    breed_risk_table.json    {"pit_bull": 75, ...}        snake_case -> 0-100 risk
    emotion_labels.json      {"0": "angry", ...}
    emotion_risk_table.json  {"angry": 90, ...}

Breed display names ("Afghan hound") and risk-table keys ("afghan_hound")
use different conventions, and the risk table contains dirty keys
(e.g. " Staffordshire_bull_terrier" with a leading space). All lookups
normalize via ``normalize_breed`` so mismatches degrade to the fallback
risk instead of raising.
"""

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

FALLBACK_RISK = 50
UNKNOWN_BREED = "unknown"
UNKNOWN_EMOTION = "unknown"


def normalize_breed(name: str) -> str:
    """'Afghan hound' -> 'afghan_hound'. Strips whitespace/dirty keys."""
    return name.strip().lower().replace(" ", "_").replace("-", "_")


class RiskTable:
    """In-memory label + risk lookups loaded once at startup."""

    def __init__(self, model_dir: str | Path):
        model_dir = Path(model_dir)
        self.breed_labels = self._load_json(model_dir / "breed_labels.json")
        self.emotion_labels = self._load_json(model_dir / "emotion_labels.json")
        raw_breed_risk = self._load_json(model_dir / "breed_risk_table.json")
        raw_emotion_risk = self._load_json(model_dir / "emotion_risk_table.json")

        # Normalize risk-table keys (handles leading spaces, case, hyphens).
        self.breed_risk = {
            normalize_breed(k): int(v) for k, v in raw_breed_risk.items()
        }
        self.emotion_risk = {
            k.strip().lower(): int(v) for k, v in raw_emotion_risk.items()
        }
        logger.info(
            "RiskTable: %d breeds, %d breed-risk entries, %d emotions",
            len(self.breed_labels),
            len(self.breed_risk),
            len(self.emotion_labels),
        )

    @staticmethod
    def _load_json(path: Path) -> dict:
        if not path.is_file():
            raise FileNotFoundError(f"Risk table file not found: {path}")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)

    # ── Breed ────────────────────────────────────────────────
    def breed_name(self, idx: int) -> str:
        return self.breed_labels.get(str(idx), UNKNOWN_BREED)

    def breed_risk_score(self, name: str) -> int:
        return self.breed_risk.get(normalize_breed(name), FALLBACK_RISK)

    # ── Emotion ──────────────────────────────────────────────
    def emotion_name(self, idx: int) -> str:
        return self.emotion_labels.get(str(idx), UNKNOWN_EMOTION)

    def emotion_risk_score(self, name: str) -> int:
        return self.emotion_risk.get(name.strip().lower(), FALLBACK_RISK)
