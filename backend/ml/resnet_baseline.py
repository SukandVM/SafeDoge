"""ResNet50 multi-task BASELINE — training-time only, never imported at runtime.

Internet baseline for docs/BASELINE_COMPARISON.md. Mirrors the notebook's
``MultiTaskDogModel`` (SafeDoge_DogRisk_Model.ipynb) and
``backend/multi_task_model.py`` exactly, swapping only the backbone:

    EfficientNet-B0 (1280-d, ~5.3M)  ->  ResNet50 (2048-d, ~25.6M)

Everything else stays identical so the comparison isolates the backbone:
same 224x224 ImageNet-norm transforms, same 80/10/10 stratified split,
same masked multi-task loss (0.6*breed + 0.4*emotion with UNKNOWN sentinel),
same Adam(lr=1e-4, wd=1e-4) + CosineAnnealing(T_max=EPOCHS) + grad-clip 1.0,
same ONNX export contract (input / breed_logits[120] / emotion_logits[4]).

Literature priors (see docs/BASELINE_COMPARISON.md for sources):
    breed Top-1  ~76-85% (Top-5 ~98%), emotion ~67-68%.
    If this baseline beats dog_risk_model.onnx on your test_loader, the
    EfficientNet claim does not hold — report both.

Usage (Kaggle / local training env with torch + torchvision):
    from backend.ml.resnet_baseline import MultiTaskResNetBaseline
    model = MultiTaskResNetBaseline(num_breeds=120, num_emotions=4)
    # ... same train_one_epoch / validate loop as the notebook ...

Do NOT add to backend/ml/__init__.py and do NOT import from backend
runtime (which is ONNX-only, no torch dependency).
"""

import torch
import torch.nn as nn
import torch.nn.functional as F

try:
    from torchvision import models
except ImportError:  # training env only; backend server has no torch
    models = None  # type: ignore

NUM_BREEDS = 120
NUM_EMOTIONS = 4
BACKBONE_FEATURES = 2048  # ResNet50 avgpool out

# Must match the notebook Config + backend/ml/dog_model.py preprocess.
IMG_SIZE = 224
IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]
BREED_LOSS_WEIGHT = 0.6
EMOTION_LOSS_WEIGHT = 0.4


class MultiTaskResNetBaseline(nn.Module):
    """ResNet50 backbone + identical breed/emotion heads to production model.

    Architecture:
        Input (3, 224, 224)
        -> ResNet50 (ImageNet pretrained, fc replaced by Identity) -> 2048-d
        -> Breed Head:   Dropout(0.3) -> Linear(2048, 512) -> BN -> ReLU
                         -> Dropout(0.2) -> Linear(512, num_breeds)
        -> Emotion Head: Dropout(0.3) -> Linear(2048, 128) -> BN -> ReLU
                         -> Linear(128, num_emotions)
    """

    def __init__(self, num_breeds: int = NUM_BREEDS, num_emotions: int = NUM_EMOTIONS):
        super().__init__()
        if models is None:
            raise ImportError("torchvision is required to build the ResNet50 baseline.")
        backbone = models.resnet50(weights=models.ResNet50_Weights.IMAGENET1K_V2)
        backbone.fc = nn.Identity()  # keep avgpool 2048-d features
        self.backbone = backbone

        self.breed_head = nn.Sequential(
            nn.Dropout(0.3),
            nn.Linear(BACKBONE_FEATURES, 512),
            nn.BatchNorm1d(512),
            nn.ReLU(inplace=True),
            nn.Dropout(0.2),
            nn.Linear(512, num_breeds),
        )
        self.emotion_head = nn.Sequential(
            nn.Dropout(0.3),
            nn.Linear(BACKBONE_FEATURES, 128),
            nn.BatchNorm1d(128),
            nn.ReLU(inplace=True),
            nn.Linear(128, num_emotions),
        )

    def forward(self, x: torch.Tensor):
        features = self.backbone(x)  # [B, 2048]
        return self.breed_head(features), self.emotion_head(features)

    def predict(self, x: torch.Tensor):
        self.eval()
        with torch.no_grad():
            breed_logits, emotion_logits = self.forward(x)
            breed_probs = F.softmax(breed_logits, dim=-1)
            emotion_probs = F.softmax(emotion_logits, dim=-1)
            breed_pred = torch.argmax(breed_probs, dim=-1)
            emotion_pred = torch.argmax(emotion_probs, dim=-1)
        return breed_pred, emotion_pred, breed_probs, emotion_probs


def masked_multitask_loss(breed_logits, emotion_logits, breeds, emotions,
                           breed_unknown_idx=NUM_BREEDS,
                           emotion_unknown_idx=NUM_EMOTIONS):
    """Same masked loss as the notebook: skips UNKNOWN-sentinel labels."""
    loss = torch.tensor(0.0, device=breed_logits.device)
    breed_mask = breeds != breed_unknown_idx
    emotion_mask = emotions != emotion_unknown_idx
    if breed_mask.sum() > 0:
        loss = loss + BREED_LOSS_WEIGHT * F.cross_entropy(
            breed_logits[breed_mask], breeds[breed_mask])
    if emotion_mask.sum() > 0:
        loss = loss + EMOTION_LOSS_WEIGHT * F.cross_entropy(
            emotion_logits[emotion_mask], emotions[emotion_mask])
    return loss


def build_optimizer_and_scheduler(model: nn.Module, lr: float = 1e-4,
                                  weight_decay: float = 1e-4, t_max: int = 25):
    """Same optimizer/scheduler as the notebook for a fair ablation."""
    optimizer = torch.optim.Adam(
        model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=t_max, eta_min=1e-6)
    return optimizer, scheduler
