"""SafeDoge AI backend — FastAPI app (Phase 1).

Endpoints:
    GET  /health        liveness + model status (no auth)
    POST /api/analyze   breed + emotion + risk for an image URL

Auth: if BACKEND_API_KEY is set, /api/analyze requires a matching
``X-API-Key`` header. Empty key = local dev, check disabled.

Run locally:
    cd backend
    uvicorn main:app --host 0.0.0.0 --port 8000
"""

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

import config
from ml.dog_model import DogModel
from ml.risk_table import RiskTable
from models import AnalyzeRequest, AnalyzeResponse, HealthResponse
from pipeline import AnalysisPipeline

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO))
logger = logging.getLogger(__name__)

pipeline: AnalysisPipeline | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline
    logger.info("Loading model from %s ...", config.ONNX_MODEL_PATH)
    model = DogModel(config.ONNX_MODEL_PATH)
    risk_table = RiskTable(config.MODEL_DIR)
    pipeline = AnalysisPipeline(
        model,
        risk_table,
        max_image_bytes=config.MAX_IMAGE_BYTES,
        download_timeout=config.DOWNLOAD_TIMEOUT_SECONDS,
    )
    logger.info("Backend ready (env=%s)", config.ENVIRONMENT)
    yield
    pipeline = None


app = FastAPI(title="SafeDoge AI Backend", version=config.API_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


def get_pipeline() -> AnalysisPipeline:
    if pipeline is None:
        raise HTTPException(status_code=503, detail="Model not loaded yet")
    return pipeline


async def verify_api_key(x_api_key: str | None = Header(default=None)):
    """Reject unauthenticated callers when a server key is configured."""
    if config.BACKEND_API_KEY and x_api_key != config.BACKEND_API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


@app.get("/health", response_model=HealthResponse)
async def health():
    return HealthResponse(
        status="ok" if pipeline else "loading",
        model_loaded=pipeline is not None,
        version=config.API_VERSION,
    )


@app.post("/api/analyze", response_model=AnalyzeResponse)
async def analyze(
    body: AnalyzeRequest,
    pipe: AnalysisPipeline = Depends(get_pipeline),
    _: None = Depends(verify_api_key),
):
    try:
        url = str(body.image_url)
        logger.info(
            "[ANALYZE_RECV] behavior=%s dog_count=%s url=...%s",
            body.behavior, body.dog_count, url[-40:],
        )
        result = await pipe.analyze(
            url,
            behavior=body.behavior,
            dog_count=body.dog_count,
        )
        logger.info(
            "[ANALYZE_SEND] breed=%s emotion=%s risk=%s level=%s",
            result.get("breed"), result.get("emotion"),
            result.get("risk_score"), result.get("risk_level"),
        )
        return result
    except httpx.HTTPError as exc:
        logger.warning("Image download failed: %s", exc)
        raise HTTPException(status_code=422, detail=f"Could not fetch image: {exc}")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    except Exception:  # noqa: BLE001 — never leak tracebacks to the client
        logger.exception("Analysis failed")
        raise HTTPException(status_code=500, detail="Analysis failed")
