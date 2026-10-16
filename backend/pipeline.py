"""Analysis pipeline: image URL -> model prediction -> risk assessment.

Layer 1 (backend logic, always runs): download image, ONNX inference,
risk-table lookup, weighted risk formula.

Layer 2 (RAG enrichment, Phase 2): breed info, safety guides, area
history via pgvector. Currently returns an empty context; the hook is
in place so Phase 2 plugs in without changing this flow.

Layer 3 (Gemini reasoning, Phase 2): natural-language explanation.
Falls back to a deterministic model+RAG summary when Gemini is
unavailable — the response shape never changes.
"""

import logging

import httpx

import risk as risk_engine
from ml.dog_model import DogModel
from ml.risk_table import RiskTable

logger = logging.getLogger(__name__)


def build_fallback_reasoning(
    breed: str,
    breed_confidence: float,
    emotion: str,
    emotion_confidence: float,
    rag_context: dict,
) -> str:
    """Deterministic reasoning from model + RAG when Gemini is unavailable."""
    parts = [
        f"Identified as {breed} ({breed_confidence:.0%} confidence).",
        f"Emotion: {emotion} ({emotion_confidence:.0%} confidence).",
    ]
    safety = (rag_context or {}).get("safety_guide")
    if safety:
        parts.append(f"Safety: {safety}")
    return " ".join(parts)


class AnalysisPipeline:
    """Stateful pipeline holding the loaded model + risk tables."""

    def __init__(
        self,
        model: DogModel,
        risk_table: RiskTable,
        max_image_bytes: int = 10 * 1024 * 1024,
        download_timeout: int = 15,
    ):
        self.model = model
        self.risk_table = risk_table
        self.max_image_bytes = max_image_bytes
        self.download_timeout = download_timeout

    async def download_image(self, url: str) -> bytes:
        """Fetch an image URL (Cloudinary) with size + timeout guards."""
        async with httpx.AsyncClient(timeout=self.download_timeout) as client:
            resp = await client.get(url, follow_redirects=True)
            resp.raise_for_status()
            data = resp.content
        if len(data) > self.max_image_bytes:
            raise ValueError(
                f"Image too large: {len(data)} bytes "
                f"(limit {self.max_image_bytes})"
            )
        content_type = resp.headers.get("content-type", "")
        if content_type and not content_type.startswith("image/"):
            logger.warning("Unexpected content-type %s for %s", content_type, url)
        logger.info("[IMG_DOWNLOAD] bytes=%d content_type=%s", len(data), content_type)
        return data

    async def analyze(
        self,
        image_url: str,
        behavior: str | None = None,
        dog_count: int | None = None,
    ) -> dict:
        """Run the full Layer 1 pipeline on a single image URL."""
        image_bytes = await self.download_image(image_url)
        pred = self.model.predict(image_bytes)

        breed = self.risk_table.breed_name(pred["breed_idx"])
        emotion = self.risk_table.emotion_name(pred["emotion_idx"])
        breed_risk = self.risk_table.breed_risk_score(breed)
        emotion_risk = self.risk_table.emotion_risk_score(emotion)

        assessment = risk_engine.calculate_risk(
            breed_risk, emotion_risk, behavior, dog_count
        )

        # Phase 2 hooks: RAG context + Gemini reasoning plug in here.
        rag_context: dict = {}
        reasoning = build_fallback_reasoning(
            breed,
            pred["breed_confidence"],
            emotion,
            pred["emotion_confidence"],
            rag_context,
        )

        return {
            "breed": breed,
            "breed_confidence": round(pred["breed_confidence"], 4),
            "emotion": emotion,
            "emotion_confidence": round(pred["emotion_confidence"], 4),
            **assessment,
            "rag_context": rag_context,
            "reasoning": reasoning,
        }
