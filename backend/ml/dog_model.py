"""ONNX Runtime inference for the multi-task dog model.

Loads ``dog_risk_model.onnx`` (EfficientNet-B0 backbone + breed/emotion heads)
and mirrors the notebook's ``val_test_transform`` exactly:

    Resize(256) -> CenterCrop(224) -> ToTensor
    -> Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])

ONNX contract (from SafeDoge_DogRisk_Model.ipynb export cell):
    input:  'input'           float32 [B, 3, 224, 224]
    outputs: 'breed_logits'   float32 [B, 120]
             'emotion_logits' float32 [B, 4]
"""

import io
import logging
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image

logger = logging.getLogger(__name__)

# Verified against SafeDoge_DogRisk_Model.ipynb (IMAGENET_MEAN / IMAGENET_STD,
# val_test_transform: Resize(256) -> CenterCrop(224)).
RESIZE_EDGE = 256
CROP_SIZE = 224
IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)

ONNX_INPUT_NAME = "input"
ONNX_BREED_OUTPUT = "breed_logits"
ONNX_EMOTION_OUTPUT = "emotion_logits"


def preprocess(image_bytes: bytes) -> np.ndarray:
    """Resize -> center-crop -> normalize -> NCHW float32 batch of 1."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = img.convert("RGB")

        # Resize so the short edge == 256 (torchvision Resize(256) semantics).
        w, h = img.size
        scale = RESIZE_EDGE / min(w, h)
        img = img.resize((round(w * scale), round(h * scale)), Image.BILINEAR)

        # CenterCrop(224).
        w, h = img.size
        left = (w - CROP_SIZE) // 2
        top = (h - CROP_SIZE) // 2
        img = img.crop((left, top, left + CROP_SIZE, top + CROP_SIZE))

        arr = np.asarray(img, dtype=np.float32) / 255.0  # HWC, [0, 1]

    arr = (arr - IMAGENET_MEAN) / IMAGENET_STD
    arr = arr.transpose(2, 0, 1)  # HWC -> CHW
    return np.expand_dims(arr, axis=0).astype(np.float32)  # [1, 3, 224, 224]


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - logits.max(axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=-1, keepdims=True)


class DogModel:
    """Thin wrapper around an ONNX Runtime session for dog breed + emotion."""

    def __init__(self, model_path: str | Path, intra_op_threads: int = 2):
        model_path = Path(model_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"ONNX model not found: {model_path}")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_threads
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.session = ort.InferenceSession(
            str(model_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        logger.info("Loaded ONNX model from %s", model_path)

    def predict(self, image_bytes: bytes) -> dict:
        """Run inference. Returns breed/emotion indices + confidences."""
        tensor = preprocess(image_bytes)
        breed_logits, emotion_logits = self.session.run(
            [ONNX_BREED_OUTPUT, ONNX_EMOTION_OUTPUT],
            {ONNX_INPUT_NAME: tensor},
        )
        breed_probs = _softmax(np.asarray(breed_logits)[0])
        emotion_probs = _softmax(np.asarray(emotion_logits)[0])
        breed_idx = int(np.argmax(breed_probs))
        emotion_idx = int(np.argmax(emotion_probs))
        return {
            "breed_idx": breed_idx,
            "breed_confidence": float(breed_probs[breed_idx]),
            "emotion_idx": emotion_idx,
            "emotion_confidence": float(emotion_probs[emotion_idx]),
        }
