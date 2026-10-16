"""Pydantic request/response schemas for the SafeDoge API."""

from pydantic import BaseModel, Field, HttpUrl


class AnalyzeRequest(BaseModel):
    """POST /api/analyze body."""

    image_url: HttpUrl = Field(
        ..., description="Publicly reachable image URL (Cloudinary)."
    )
    behavior: str | None = Field(
        default=None,
        description="User-reported behavior: calm | alert | aggressive | attacking | pack",
    )
    dog_count: int | None = Field(
        default=None, ge=1, le=50, description="Reported number of dogs."
    )


class RiskAxis(BaseModel):
    risk: float
    weight: float
    contribution: float


class RiskBreakdown(BaseModel):
    breed: RiskAxis
    emotion: RiskAxis
    context: RiskAxis


class AnalyzeResponse(BaseModel):
    breed: str
    breed_confidence: float
    emotion: str
    emotion_confidence: float
    risk_score: int
    risk_level: str
    risk_color: str
    breakdown: RiskBreakdown
    rag_context: dict = Field(default_factory=dict)
    reasoning: str


class HealthResponse(BaseModel):
    status: str
    model_loaded: bool
    version: str
